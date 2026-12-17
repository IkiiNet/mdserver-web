# coding:utf-8

import sys
import io
import os
import time
import re
import json
import subprocess
from datetime import datetime, timezone

# print(sys.platform)
if sys.platform != "darwin":
    os.chdir("/www/server/mdserver-web")

web_dir = os.getcwd() + "/web"
if os.path.exists(web_dir):
    sys.path.append(web_dir)
    os.chdir(web_dir)

import core.mw as mw
import core.db as db

app_debug = False
if mw.isAppleSystem():
    app_debug = True


def getPluginName():
    return 'backup_s3'


def getPluginDir():
    return mw.getPluginDir() + '/' + getPluginName()


sys.path.append(getPluginDir() + "/class")
from s3_client import S3Client, S3Error


def getServerDir():
    return mw.getServerDir() + '/' + getPluginName()


def status():
    return 'start'


def start():
    return 'ok'


def stop():
    return 'ok'


def restart():
    return 'ok'


def reload():
    return 'ok'


def installPreInspection():
    return 'ok'


def _cfg_file():
    return getServerDir() + "/cfg.json"


def _default_conf():
    return {
        'endpoint': '',
        'region': 'us-east-1',
        'bucket': '',
        'access_key': '',
        'secret_key': '',
        'backup_path': '/backup',
        'use_path_style': True,
    }


def _load_conf():
    cfg = _cfg_file()
    if not os.path.exists(cfg):
        return None
    try:
        data = json.loads(mw.readFile(cfg))
        if not isinstance(data, dict):
            return None
        merged = _default_conf()
        merged.update(data)
        return merged
    except Exception:
        return None


def _is_true(value):
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ('1', 'true', 'yes', 'on')


def _normalize_endpoint(value):
    endpoint = (value or '').strip().rstrip('/')
    if not endpoint:
        return ''
    if '://' not in endpoint:
        endpoint = 'https://' + endpoint
    return endpoint


def _normalize_prefix(value):
    raw = (value or '').strip().replace('\\', '/')
    raw = re.sub(r'/+', '/', raw).strip('/')
    if not raw:
        raw = 'backup'
    parts = [p for p in raw.split('/') if p]
    if any(p in ('.', '..') for p in parts):
        raise ValueError('存储路径不合法')
    return '/'.join(parts)


def _normalize_ui_path(value):
    raw = (value or '/').strip().replace('\\', '/')
    if not raw.startswith('/'):
        raw = '/' + raw
    raw = re.sub(r'/+', '/', raw)
    parts = [p for p in raw.split('/') if p]
    if any(p in ('.', '..') for p in parts):
        raise ValueError('路径不合法')
    if not parts:
        return '/'
    return '/' + '/'.join(parts)


def _remote_dir(cfg, ui_path):
    prefix = _normalize_prefix(cfg.get('backup_path', '/backup'))
    path = _normalize_ui_path(ui_path)
    if path == '/':
        return prefix
    return prefix + path


def _remote_listing_prefix(cfg, ui_path):
    return _remote_dir(cfg, ui_path).rstrip('/') + '/'


def _safe_child_name(name):
    value = (name or '').strip()
    if value == '' or value in ('.', '..') or '/' in value or '\\' in value:
        return ''
    return value


def _format_s3_time(value):
    if not value:
        return ''
    try:
        text = value.strip()
        if text.endswith('Z'):
            text = text[:-1] + '+00:00'
        dt = datetime.fromisoformat(text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return time.strftime('%Y%m%d%H%M%S', time.localtime(dt.timestamp()))
    except Exception:
        digits = ''.join(ch for ch in value if ch.isdigit())
        return (digits + '00000000000000')[:14]


def _human_size(size):
    try:
        num = float(size)
    except Exception:
        return str(size)
    for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
        if num < 1024.0 or unit == 'TB':
            if unit == 'B':
                return '%d %s' % (int(num), unit)
            return '%.2f %s' % (num, unit)
        num /= 1024.0


def getConf():
    data = _load_conf()
    if data is None:
        return mw.returnJson(False, "未配置", _default_conf())
    return mw.returnJson(True, "OK", data)


def setConf():
    args = mw.getPluginArgs()
    data = mw.checkPluginArgs(args, ['endpoint', 'region', 'bucket',
                                     'access_key', 'secret_key', 'backup_path'])
    if not data[0]:
        return data[1]

    endpoint = _normalize_endpoint(args.get('endpoint', ''))
    region = (args.get('region', '') or '').strip() or 'us-east-1'
    bucket = (args.get('bucket', '') or '').strip()
    access_key = (args.get('access_key', '') or '').strip()
    secret_key = (args.get('secret_key', '') or '').strip()

    old_conf = _load_conf()
    if not secret_key and old_conf:
        secret_key = old_conf.get('secret_key', '')

    if not endpoint:
        return mw.returnJson(False, 'Endpoint 不能为空', [])
    if not bucket:
        return mw.returnJson(False, 'Bucket 不能为空', [])
    if not access_key:
        return mw.returnJson(False, 'Access Key 不能为空', [])
    if not secret_key:
        return mw.returnJson(False, 'Secret Key 不能为空', [])

    try:
        backup_path = '/backup' if (args.get('backup_path', '') or '').strip() == '' else args.get('backup_path', '')
        prefix = _normalize_prefix(backup_path)
    except ValueError as e:
        return mw.returnJson(False, str(e), [])

    conf = {
        'endpoint': endpoint,
        'region': region,
        'bucket': bucket,
        'access_key': access_key,
        'secret_key': secret_key,
        'backup_path': '/' + prefix,
        'use_path_style': _is_true(args.get('use_path_style', True)),
    }

    try:
        client = S3Client(conf, timeout=30)
        try:
            client.list_objects(prefix=prefix.rstrip('/') + '/', max_keys=1)
        finally:
            client.close()
    except Exception as e:
        return mw.returnJson(False, "S3连接校验失败，请核实配置!\n" + str(e), [])

    try:
        server_dir = getServerDir()
        if not os.path.exists(server_dir):
            os.makedirs(server_dir)
        cfg = _cfg_file()
        mw.writeFile(cfg, json.dumps(conf, ensure_ascii=False, indent=2))
        try:
            os.chmod(cfg, 0o600)
        except Exception:
            pass
        return mw.returnJson(True, '设置成功', [])
    except Exception as e:
        return mw.returnJson(False, '配置保存失败: ' + str(e), [])


def _require_client():
    conf = _load_conf()
    if conf is None:
        return None, None, mw.returnJson(False, "未配置S3存储空间,请点击`帐户设置`", [])
    try:
        return S3Client(conf, timeout=60), conf, None
    except Exception as e:
        return None, None, mw.returnJson(False, "S3配置无效: " + str(e), [])


def getList():
    args = mw.getPluginArgs()
    data = mw.checkPluginArgs(args, ['path'])
    if not data[0]:
        return data[1]

    client, conf, err = _require_client()
    if err:
        return err
    try:
        ui_path = _normalize_ui_path(args.get('path', '/'))
        prefix = _remote_listing_prefix(conf, ui_path)
        result = client.list_objects(prefix=prefix, delimiter='/', paginate=True)

        dirs = []
        seen_dir = set()
        for common in result['prefixes']:
            if not common.startswith(prefix):
                continue
            rel = common[len(prefix):].strip('/')
            if not rel:
                continue
            name = rel.split('/')[-1]
            if name in seen_dir:
                continue
            seen_dir.add(name)
            dirs.append({
                'name': name,
                'time': '',
                'size': 0,
                'type': None,
                'download': '',
            })

        files = []
        for obj in result['objects']:
            key = obj['key']
            if not key or key == prefix or key.endswith('/'):
                continue
            if not key.startswith(prefix):
                continue
            rel = key[len(prefix):].strip('/')
            if not rel:
                continue
            if '/' in rel:
                name = rel.split('/', 1)[0]
                if name not in seen_dir:
                    seen_dir.add(name)
                    dirs.append({
                        'name': name,
                        'time': '',
                        'size': 0,
                        'type': None,
                        'download': '',
                    })
                continue
            try:
                download = client.presign_get_url(key)
            except Exception:
                download = ''
            files.append({
                'name': rel,
                'time': _format_s3_time(obj.get('last_modified', '')),
                'size': obj.get('size', 0),
                'type': 'File',
                'download': download,
            })

        dirs.sort(key=lambda x: x['name'])
        files.sort(key=lambda x: x['name'])
        return mw.returnJson(True, "ok", {'path': ui_path, 'list': dirs + files})
    except Exception as e:
        return mw.returnJson(False, str(e), [])
    finally:
        client.close()


def createDir():
    args = mw.getPluginArgs()
    data = mw.checkPluginArgs(args, ['path', 'name'])
    if not data[0]:
        return data[1]

    client, conf, err = _require_client()
    if err:
        return err
    try:
        name = _safe_child_name(args.get('name', ''))
        if not name:
            return mw.returnJson(False, "目录名称不合法", [])
        key_prefix = _remote_listing_prefix(conf, args.get('path', '/')) + name + '/'
        client.create_dir_marker(key_prefix)
        return mw.returnJson(True, "创建成功")
    except Exception as e:
        return mw.returnJson(False, str(e))
    finally:
        client.close()


def deleteDir():
    args = mw.getPluginArgs()
    data = mw.checkPluginArgs(args, ['dir_name', 'path'])
    if not data[0]:
        return data[1]

    client, conf, err = _require_client()
    if err:
        return err
    try:
        name = _safe_child_name(args.get('dir_name', ''))
        if not name:
            return mw.returnJson(False, "目录名称不合法")
        prefix = _remote_listing_prefix(conf, args.get('path', '/')) + name + '/'
        deleted = client.delete_prefix(prefix)
        if deleted > 0:
            return mw.returnJson(True, "删除成功")
        return mw.returnJson(False, "目录不存在或为空")
    except Exception as e:
        return mw.returnJson(False, str(e))
    finally:
        client.close()


def deleteFile():
    args = mw.getPluginArgs()
    data = mw.checkPluginArgs(args, ['path', 'filename'])
    if not data[0]:
        return data[1]

    client, conf, err = _require_client()
    if err:
        return err
    try:
        name = _safe_child_name(args.get('filename', ''))
        if not name:
            return mw.returnJson(False, "文件名不合法")
        key = _remote_listing_prefix(conf, args.get('path', '/')) + name
        client.delete_object(key)
        return mw.returnJson(True, "删除成功")
    except Exception as e:
        return mw.returnJson(False, str(e))
    finally:
        client.close()


def _list_dir_files(path):
    result = set()
    if not path or not os.path.isdir(path):
        return result
    try:
        for entry in os.scandir(path):
            if entry.is_file():
                result.add(entry.name)
    except Exception:
        pass
    return result


def _backup_script_and_args(stype, name, save, echo):
    panel_dir = mw.getPanelDir()
    if stype == 'site':
        return os.path.join(panel_dir, 'scripts', 'backup.py'), ['site', name, str(save), echo]
    if stype == 'path':
        return os.path.join(panel_dir, 'scripts', 'backup.py'), ['path', name, str(save), echo]
    if stype == 'database':
        return os.path.join(panel_dir, 'scripts', 'backup.py'), ['database', name, str(save)]
    if stype.startswith('database_'):
        engine = stype[len('database_'):]
        if not re.fullmatch(r'[A-Za-z0-9_-]+', engine):
            return None, None
        return os.path.join(panel_dir, 'plugins', engine, 'scripts', 'backup.py'), ['database', name, str(save)]
    return None, None


def _backup_dir_and_rel(stype):
    backup_dir = mw.getBackupDir()
    if stype == 'site':
        return os.path.join(backup_dir, 'site'), 'site'
    if stype == 'path':
        return os.path.join(backup_dir, 'path'), 'path'
    if stype == 'database':
        return os.path.join(backup_dir, 'database', 'mysql'), 'database/mysql'
    if stype.startswith('database_'):
        engine = stype[len('database_'):]
        if not re.fullmatch(r'[A-Za-z0-9_-]+', engine):
            return '', ''
        return os.path.join(backup_dir, 'database', engine), 'database/' + engine
    return '', ''


def _target_name_from_filename(filename):
    patterns = [
        r'^web_(.+)_\d{8}_\d{6}\.',
        r'^path_(.+)_\d{8}_\d{6}\.',
        r'^db_(.+)_\d{8}_\d{6}\.',
        r'^mongodb_(.+)_\d{8}_\d{6}\.',
    ]
    for pattern in patterns:
        match = re.match(pattern, filename)
        if match:
            name = match.group(1).strip('/')
            if name and '/' not in name and '\\' not in name and '..' not in name:
                return name
            return ''
    return ''


def _remote_target_dir(remote_rel, filename):
    owner = _target_name_from_filename(filename)
    if owner:
        return remote_rel.rstrip('/') + '/' + owner
    return remote_rel.rstrip('/')


def _prune_remote(client, target_dir, keep):
    list_prefix = target_dir.rstrip('/') + '/'
    result = client.list_objects(prefix=list_prefix, paginate=True)
    keys = sorted([obj['key'] for obj in result['objects'] if obj['key'].startswith(list_prefix)], reverse=True)
    keep = max(1, int(keep))
    if len(keys) <= keep:
        return
    for key in keys[keep:]:
        try:
            client.delete_object(key)
            mw.echoInfo("---已清理远程过期备份文件：" + key)
        except Exception as e:
            mw.echoInfo("---清理远程过期备份失败[" + key + "]: " + str(e))


def backupAllFunc(stype, name, save, echo=''):
    conf = _load_conf()
    if conf is None:
        mw.echoInfo("未配置S3存储空间,无法上传备份文件!")
        return ''

    try:
        keep = int(str(save).strip())
    except Exception:
        keep = 3
    if keep < 1:
        keep = 1

    local_dir, remote_rel = _backup_dir_and_rel(stype)
    script, script_args = _backup_script_and_args(stype, name, keep, echo)
    if not script:
        mw.echoInfo("不支持的任务类型: " + str(stype))
        return ''
    if not os.path.exists(script):
        mw.echoInfo("备份脚本不存在: " + script)
        return ''

    before_files = _list_dir_files(local_dir)
    start_time = time.time()

    try:
        proc = subprocess.run(
            [sys.executable, script] + script_args,
            cwd=mw.getPanelDir(),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            universal_newlines=True,
        )
        if proc.stdout:
            print(proc.stdout.rstrip())
        if proc.returncode != 0:
            mw.echoInfo("本地备份命令执行失败, 退出码: %s" % proc.returncode)
    except Exception as e:
        mw.echoInfo("本地备份命令执行异常: " + str(e))
        return ''

    after_files = _list_dir_files(local_dir)
    new_files = sorted(after_files - before_files)
    if not new_files and os.path.isdir(local_dir):
        # 兜底: 按修改时间找出本次生成且此前不存在的文件
        for entry in os.scandir(local_dir):
            try:
                if entry.name in before_files:
                    continue
                if entry.is_file() and entry.stat().st_mtime >= start_time - 2:
                    new_files.append(entry.name)
            except Exception:
                pass
        new_files = sorted(set(new_files))

    if not new_files:
        mw.echoInfo("未找到新生成的备份文件, 跳过上传!")
        return ''

    try:
        client = S3Client(conf, timeout=300)
    except Exception as e:
        mw.echoInfo("S3客户端初始化失败: " + str(e))
        return ''

    base_prefix = _normalize_prefix(conf.get('backup_path', '/backup'))
    try:
        for filename in new_files:
            local_file = os.path.join(local_dir, filename)
            if not os.path.isfile(local_file):
                continue
            try:
                file_size = os.path.getsize(local_file)
            except Exception:
                file_size = 0
            target_dir = _remote_target_dir(remote_rel, filename)
            target_dir = base_prefix.rstrip('/') + '/' + target_dir
            object_key = target_dir + '/' + filename
            mw.echoStart('开始上传备份文件到S3')
            mw.echoInfo("本地文件: %s (%s)" % (local_file, _human_size(file_size)))
            mw.echoInfo("远程对象: %s" % object_key)
            try:
                client.upload_file(object_key, local_file)
                mw.echoEnd('上传成功')
            except Exception as e:
                mw.echoInfo("上传失败: " + str(e))
                continue
            try:
                _prune_remote(client, target_dir, keep)
            except Exception as e:
                mw.echoInfo("清理远程过期备份异常: " + str(e))
    finally:
        client.close()
    return ''


def _parse_backup_call(argv):
    if len(argv) < 2:
        return None
    func = argv[1]
    if func in ('site', 'path', 'database') or func.startswith('database_'):
        stype = func
        name = argv[2] if len(argv) > 2 else ''
        save = argv[3] if len(argv) > 3 else '3'
        echo = argv[4] if len(argv) > 4 else ''
        return stype, name, save, echo
    if '@' in func:
        # 兼容旧版 crontab.py 生成的形式: index.py <sname>@<sbody> <save>
        save = argv[2] if len(argv) > 2 else '3'
        return 'database', func, save, ''
    return None


if __name__ == "__main__":
    func = sys.argv[1] if len(sys.argv) > 1 else ''
    if func == 'status':
        print(status())
    elif func == 'start':
        print(start())
    elif func == 'stop':
        print(stop())
    elif func == 'restart':
        print(restart())
    elif func == 'reload':
        print(reload())
    elif func == 'install_pre_inspection':
        print(installPreInspection())
    elif func == 'conf':
        print(getConf())
    elif func == 'set_config':
        print(setConf())
    elif func == "get_list":
        print(getList())
    elif func == "create_dir":
        print(createDir())
    elif func == "delete_dir":
        print(deleteDir())
    elif func == 'delete_file':
        print(deleteFile())
    else:
        parsed = _parse_backup_call(sys.argv)
        if parsed is not None:
            print(backupAllFunc(*parsed))
        else:
            print('error')
