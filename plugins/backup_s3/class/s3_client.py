# coding:utf-8

'''
S3 兼容对象存储客户端（AWS Signature Version 4）。
仅使用 Python 标准库，不依赖 boto3/s3fs，可用于面板自带 Python 环境。
兼容 AWS S3、MinIO、Cloudflare R2、腾讯云 COS、Ceph RGW 等 S3 协议服务。
'''

import hashlib
import hmac
import http.client
import os
import ssl
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from urllib.parse import quote, urlparse

ALGORITHM = 'AWS4-HMAC-SHA256'
SERVICE = 's3'
EMPTY_SHA256 = hashlib.sha256(b'').hexdigest()


class S3Error(Exception):
    """S3 请求异常"""

    def __init__(self, message, status=None, code=None):
        super(S3Error, self).__init__(message)
        self.status = status
        self.code = code

    def __str__(self):
        if self.status and not self.code:
            return 'S3请求失败(%s): %s' % (self.status, self.args[0])
        return str(self.args[0])


def _local_name(tag):
    return tag.rsplit('}', 1)[-1]


def _encode_uri(text, safe='-_.~'):
    return quote(str(text), safe=safe, encoding='utf-8', errors='strict')


def _canonical_query(params):
    pairs = []
    if isinstance(params, dict):
        params = list(params.items())
    for item in (params or []):
        if len(item) < 2 or item[1] is None:
            continue
        key = _encode_uri(item[0])
        value = _encode_uri(item[1])
        pairs.append((key, value))
    pairs.sort(key=lambda x: (x[0], x[1]))
    return '&'.join('%s=%s' % (k, v) for k, v in pairs)


def _parse_error_body(body):
    code = ''
    message = ''
    if not body:
        return code, message
    try:
        root = ET.fromstring(body)
        for node in root.iter():
            name = _local_name(node.tag)
            if name == 'Code' and node.text:
                code = node.text.strip()
            elif name == 'Message' and node.text:
                message = node.text.strip()
    except Exception:
        text = body.decode('utf-8', 'replace').strip()
        message = text[:300]
    return code, message


class S3Client(object):
    def __init__(self, config, timeout=120, multipart_threshold=64 * 1024 * 1024, part_size=16 * 1024 * 1024):
        self.endpoint = (config.get('endpoint') or '').strip().rstrip('/')
        if not self.endpoint:
            raise S3Error('Endpoint 不能为空')
        if '://' not in self.endpoint:
            self.endpoint = 'https://' + self.endpoint

        parsed = urlparse(self.endpoint)
        if parsed.scheme not in ('http', 'https') or not parsed.hostname:
            raise S3Error('Endpoint 格式不正确')
        self.scheme = parsed.scheme
        self.hostname = parsed.hostname
        self.port = parsed.port or (443 if parsed.scheme == 'https' else 80)
        self.explicit_port = parsed.port is not None
        self.endpoint_path = (parsed.path or '').rstrip('/')

        self.region = (config.get('region') or 'us-east-1').strip()
        self.bucket = (config.get('bucket') or '').strip()
        self.access_key = (config.get('access_key') or '').strip()
        self.secret_key = (config.get('secret_key') or '').strip()
        style = config.get('use_path_style', True)
        if isinstance(style, str):
            self.use_path_style = style.strip().lower() in ('1', 'true', 'yes', 'on')
        else:
            self.use_path_style = bool(style)

        if not self.bucket or '/' in self.bucket:
            raise S3Error('Bucket 名称不正确')
        if not self.access_key or not self.secret_key:
            raise S3Error('Access Key / Secret Key 不能为空')
        if not self.region:
            raise S3Error('Region 不能为空')

        self.timeout = timeout
        self.multipart_threshold = multipart_threshold
        self.part_size = part_size
        self._conn = None

    # ------------------------------------------------------------------
    # HTTP / 签名基础
    # ------------------------------------------------------------------
    def _connect_host(self):
        if self.use_path_style:
            return self.hostname
        return self.bucket + '.' + self.hostname

    def _host_header(self):
        host = self._connect_host()
        if self.explicit_port:
            host += ':' + str(self.port)
        elif self.port not in (80, 443):
            host += ':' + str(self.port)
        return host

    def _path_for_key(self, key):
        encoded_key = quote(key or '', safe='/~', encoding='utf-8', errors='strict')
        if self.use_path_style:
            path = self.endpoint_path + '/' + _encode_uri(self.bucket)
            if encoded_key:
                path += '/' + encoded_key
            else:
                path += '/'
            return path
        path = self.endpoint_path + '/'
        if encoded_key:
            path += encoded_key
        return path

    def _get_conn(self):
        if self._conn is None:
            host = self._connect_host()
            if self.scheme == 'https':
                context = ssl.create_default_context()
                self._conn = http.client.HTTPSConnection(host, self.port, timeout=self.timeout, context=context)
            else:
                self._conn = http.client.HTTPConnection(host, self.port, timeout=self.timeout)
        return self._conn

    def _close_conn(self):
        if self._conn is not None:
            try:
                self._conn.close()
            except Exception:
                pass
            self._conn = None

    def close(self):
        self._close_conn()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()

    def _sign_headers(self, method, canonical_uri, params, headers, payload_hash, now=None):
        now = now or datetime.now(timezone.utc)
        amz_date = now.strftime('%Y%m%dT%H%M%SZ')
        date_stamp = now.strftime('%Y%m%d')

        lower_headers = {}
        for k, v in (headers or {}).items():
            if v is None:
                continue
            lower_headers[str(k).lower()] = str(v).strip()
        lower_headers['host'] = self._host_header()
        lower_headers['x-amz-date'] = amz_date
        lower_headers['x-amz-content-sha256'] = payload_hash

        header_names = sorted(lower_headers.keys())
        canonical_headers = ''.join('%s:%s\n' % (name, lower_headers[name]) for name in header_names)
        signed_headers = ';'.join(header_names)
        canonical_query = _canonical_query(params)
        canonical_request = '\n'.join([
            method.upper(),
            canonical_uri or '/',
            canonical_query,
            canonical_headers,
            signed_headers,
            payload_hash,
        ])
        scope = '%s/%s/%s/aws4_request' % (date_stamp, self.region, SERVICE)
        string_to_sign = '\n'.join([
            ALGORITHM,
            amz_date,
            scope,
            hashlib.sha256(canonical_request.encode('utf-8')).hexdigest(),
        ])
        k_date = hmac.new(('AWS4' + self.secret_key).encode('utf-8'), date_stamp.encode('utf-8'), hashlib.sha256).digest()
        k_region = hmac.new(k_date, self.region.encode('utf-8'), hashlib.sha256).digest()
        k_service = hmac.new(k_region, SERVICE.encode('utf-8'), hashlib.sha256).digest()
        k_signing = hmac.new(k_service, b'aws4_request', hashlib.sha256).digest()
        signature = hmac.new(k_signing, string_to_sign.encode('utf-8'), hashlib.sha256).hexdigest()
        lower_headers['authorization'] = '%s Credential=%s/%s, SignedHeaders=%s, Signature=%s' % (
            ALGORITHM, self.access_key, scope, signed_headers, signature
        )
        return lower_headers

    def _request(self, method, key='', params=None, body=None, headers=None, retries=3):
        method = method.upper()
        payload = body if body is not None else b''
        payload_hash = hashlib.sha256(payload).hexdigest()
        canonical_uri = self._path_for_key(key)
        canonical_query = _canonical_query(params)
        target = canonical_uri + (('?' + canonical_query) if canonical_query else '')

        last_error = None
        for attempt in range(max(1, retries)):
            try:
                req_headers = {'Host': self._host_header()}
                if headers:
                    req_headers.update(headers)
                if body is not None:
                    req_headers['Content-Length'] = str(len(body))
                signed_headers = self._sign_headers(method, canonical_uri, params, req_headers, payload_hash)
                conn = self._get_conn()
                conn.request(method, target, body=payload if body is not None else None, headers=signed_headers)
                resp = conn.getresponse()
                resp_body = resp.read()
                status = resp.status
                resp_headers = {}
                for k, v in resp.getheaders():
                    resp_headers[k.lower()] = v

                if status < 400:
                    return status, resp_headers, resp_body

                code, message = _parse_error_body(resp_body)
                detail = ''
                if code or message:
                    detail = '%s %s' % (code, message)
                else:
                    detail = 'HTTP %s' % status
                error = S3Error('S3请求失败(%s): %s' % (status, detail.strip()), status, code)
                if status in (408, 429, 500, 502, 503, 504) and attempt < retries - 1:
                    last_error = error
                    self._close_conn()
                    time.sleep(min(2 ** attempt, 4))
                    continue
                raise error
            except S3Error:
                raise
            except Exception as e:
                last_error = S3Error('S3网络请求失败: %s' % str(e))
                self._close_conn()
                if attempt < retries - 1:
                    time.sleep(min(2 ** attempt, 4))
                    continue
                raise last_error
        raise last_error or S3Error('S3请求失败')

    # ------------------------------------------------------------------
    # 对象操作
    # ------------------------------------------------------------------
    def list_objects(self, prefix='', delimiter='', max_keys=1000, paginate=False):
        base_params = [('list-type', '2'), ('max-keys', str(max_keys))]
        if prefix:
            base_params.append(('prefix', prefix))
        if delimiter:
            base_params.append(('delimiter', delimiter))

        objects = []
        prefixes = []
        token = None
        while True:
            params = list(base_params)
            if token:
                params.append(('continuation-token', token))
            _, _, data = self._request('GET', '', params=params)
            truncated = False
            next_token = None
            if data:
                try:
                    root = ET.fromstring(data)
                except ET.ParseError:
                    raise S3Error('S3返回的列表数据无法解析')
                for child in root:
                    name = _local_name(child.tag)
                    if name == 'Contents':
                        item = {}
                        for sub in child:
                            item[_local_name(sub.tag)] = sub.text or ''
                        objects.append({
                            'key': item.get('Key', ''),
                            'size': int(item.get('Size') or 0),
                            'last_modified': item.get('LastModified', ''),
                            'etag': item.get('ETag', ''),
                        })
                    elif name == 'CommonPrefixes':
                        for sub in child:
                            if _local_name(sub.tag) == 'Prefix' and sub.text:
                                prefixes.append(sub.text)
                    elif name == 'IsTruncated':
                        truncated = (child.text or '').strip().lower() == 'true'
                    elif name == 'NextContinuationToken':
                        next_token = child.text
            if not paginate or not truncated or not next_token:
                break
            token = next_token
        return {'objects': objects, 'prefixes': prefixes}

    def put_object(self, key, data, content_type='application/octet-stream'):
        if isinstance(data, str):
            data = data.encode('utf-8')
        headers = {}
        if content_type:
            headers['Content-Type'] = content_type
        self._request('PUT', key, body=data, headers=headers)
        return True

    def create_dir_marker(self, key_prefix):
        if not key_prefix.endswith('/'):
            key_prefix += '/'
        return self.put_object(key_prefix, b'', content_type='application/x-directory')

    def delete_object(self, key):
        self._request('DELETE', key)
        return True

    def delete_prefix(self, prefix):
        result = self.list_objects(prefix=prefix, paginate=True)
        deleted = 0
        for obj in result['objects']:
            self.delete_object(obj['key'])
            deleted += 1
        return deleted

    def upload_file(self, key, local_path, content_type='application/octet-stream', progress_cb=None):
        if not os.path.isfile(local_path):
            raise S3Error('本地文件不存在: ' + local_path)
        total_size = os.path.getsize(local_path)
        if total_size == 0:
            self.put_object(key, b'', content_type)
            if progress_cb:
                progress_cb(0, 0)
            return True
        if total_size <= self.multipart_threshold:
            with open(local_path, 'rb') as fh:
                data = fh.read()
            self.put_object(key, data, content_type)
            if progress_cb:
                progress_cb(total_size, total_size)
            return True
        return self._multipart_upload(key, local_path, total_size, content_type, progress_cb)

    def _multipart_upload(self, key, local_path, total_size, content_type, progress_cb=None):
        _, _, data = self._request('POST', key, params=[('uploads', '')], body=b'')
        upload_id = ''
        if data:
            try:
                root = ET.fromstring(data)
                for node in root.iter():
                    if _local_name(node.tag) == 'UploadId' and node.text:
                        upload_id = node.text.strip()
                        break
            except ET.ParseError:
                pass
        if not upload_id:
            raise S3Error('创建分片上传失败: 未返回 UploadId')

        parts = []
        uploaded = 0
        try:
            with open(local_path, 'rb') as fh:
                part_number = 1
                while True:
                    chunk = fh.read(self.part_size)
                    if not chunk:
                        break
                    headers = {'Content-Type': content_type}
                    _, resp_headers, _ = self._request(
                        'PUT', key,
                        params=[('partNumber', str(part_number)), ('uploadId', upload_id)],
                        body=chunk,
                        headers=headers
                    )
                    etag = resp_headers.get('etag', '')
                    if not etag:
                        raise S3Error('分片 %s 上传失败: 未返回 ETag' % part_number)
                    parts.append((part_number, etag))
                    uploaded += len(chunk)
                    if progress_cb:
                        progress_cb(uploaded, total_size)
                    part_number += 1

            root = ET.Element('CompleteMultipartUpload')
            for number, etag in parts:
                part = ET.SubElement(root, 'Part')
                ET.SubElement(part, 'PartNumber').text = str(number)
                ET.SubElement(part, 'ETag').text = etag
            xml_body = ET.tostring(root, encoding='utf-8')
            self._request('POST', key, params=[('uploadId', upload_id)], body=xml_body,
                          headers={'Content-Type': 'application/xml'})
            return True
        except Exception:
            try:
                self._request('DELETE', key, params=[('uploadId', upload_id)], retries=1)
            except Exception:
                pass
            raise

    def presign_get_url(self, key, expires=3600, now=None):
        now = now or datetime.now(timezone.utc)
        amz_date = now.strftime('%Y%m%dT%H%M%SZ')
        date_stamp = now.strftime('%Y%m%d')
        scope = '%s/%s/%s/aws4_request' % (date_stamp, self.region, SERVICE)
        params = [
            ('X-Amz-Algorithm', ALGORITHM),
            ('X-Amz-Credential', '%s/%s' % (self.access_key, scope)),
            ('X-Amz-Date', amz_date),
            ('X-Amz-Expires', str(int(expires))),
            ('X-Amz-SignedHeaders', 'host'),
        ]
        canonical_query = _canonical_query(params)
        canonical_uri = self._path_for_key(key)
        host = self._host_header()
        canonical_headers = 'host:%s\n' % host
        signed_headers = 'host'
        canonical_request = '\n'.join([
            'GET', canonical_uri, canonical_query, canonical_headers, signed_headers, 'UNSIGNED-PAYLOAD'
        ])
        string_to_sign = '\n'.join([
            ALGORITHM,
            amz_date,
            scope,
            hashlib.sha256(canonical_request.encode('utf-8')).hexdigest(),
        ])
        k_date = hmac.new(('AWS4' + self.secret_key).encode('utf-8'), date_stamp.encode('utf-8'), hashlib.sha256).digest()
        k_region = hmac.new(k_date, self.region.encode('utf-8'), hashlib.sha256).digest()
        k_service = hmac.new(k_region, SERVICE.encode('utf-8'), hashlib.sha256).digest()
        k_signing = hmac.new(k_service, b'aws4_request', hashlib.sha256).digest()
        signature = hmac.new(k_signing, string_to_sign.encode('utf-8'), hashlib.sha256).hexdigest()
        return '%s://%s%s?%s&X-Amz-Signature=%s' % (
            self.scheme, host, canonical_uri, canonical_query, signature
        )
