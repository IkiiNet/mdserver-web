
/* 兼容：部分面板版本的 public.js 未提供 htmlEncode/jsEncode/toSize 等全局函数，
   为让本插件在任何面板版本都能独立工作，这里补齐缺失的实现（仅在缺失时定义，不覆盖已有实现）。 */
(function(){
    if (typeof window.htmlEncode !== 'function') {
        window.htmlEncode = function(s){
            if (s === null || typeof s === 'undefined') return '';
            return String(s).replace(/[&<>"']/g, function(c){
                return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c];
            });
        };
    }
    if (typeof window.jsEncode !== 'function') {
        window.jsEncode = function(s){
            if (s === null || typeof s === 'undefined') return '';
            return String(s).replace(/[\\'"<>&\r\n\u2028\u2029]/g, function(c){
                switch(c){
                    case '\\': return '\\\\';
                    case "'": return "\\'";
                    case '"': return '\\"';
                    case '\r': return '\\r';
                    case '\n': return '\\n';
                    case '<': return '\\x3c';
                    case '>': return '\\x3e';
                    default: return c;
                }
            });
        };
    }
    if (typeof window.toSize !== 'function') {
        window.toSize = function(a){
            var d = [" B"," KB"," MB"," GB"," TB"," PB"]; var e = 1024;
            for (var b = 0; b < d.length; b++){ if (a < e) return (b == 0 ? a : a.toFixed(2)) + d[b]; a /= e; }
            return a + ' PB';
        };
    }
    if (typeof window.toArrayObject !== 'function') {
        window.toArrayObject = function(str){
            var data = {}; var kv = (str||'').split('&');
            for (var i = 0; i < kv.length; i++){ var v = kv[i].split('='); if (v[0]) data[v[0]] = v.slice(1).join('='); }
            return data;
        };
    }
})();

function s3Post(method, args, callback){
    var _args = null;
    if (typeof(args) == 'string'){
        _args = JSON.stringify(toArrayObject(args));
    } else {
        _args = JSON.stringify(args);
    }

    var loadT = layer.msg('正在获取...', { icon: 16, time: 0, shade: 0.3 });
    $.post('/plugins/run', {name:'backup_s3', func:method, args:_args}, function(data) {
        layer.close(loadT);
        if (!data.status){
            layer.msg(data.msg,{icon:0,time:2000,shade: [0.3, '#000']});
            return;
        }
        if(typeof(callback) == 'function'){
            callback(data);
        }
    },'json');
}

function getS3LocalTime(data){
    if (!data || data.length < 14){
        return '-';
    }
    return data.slice(0,4)+"/"+data.slice(4,6)+"/"+data.slice(6,8)
        + " " + data.slice(8,10)+":"+data.slice(10,12)+":"+data.slice(12,14);
}

// 帐户设置（单实例：避免重复打开/叠加导致“闪一下就没”）
var _s3CfgIndex = null;
function _closeS3Cfg(){
    if(_s3CfgIndex != null){
        try{ layer.close(_s3CfgIndex); }catch(e){}
        _s3CfgIndex = null;
    }
}
function s3Config(){
    _closeS3Cfg();
    s3Post('conf', {}, function(rdata){
        var parsed = $.parseJSON(rdata.data);
        var token = parsed.data || {};
        if (typeof(token.endpoint) == 'undefined') token.endpoint = '';
        if (typeof(token.region) == 'undefined' || token.region == '') token.region = 'us-east-1';
        if (typeof(token.bucket) == 'undefined') token.bucket = '';
        if (typeof(token.access_key) == 'undefined') token.access_key = '';
        if (typeof(token.secret_key) == 'undefined') token.secret_key = '';
        if (typeof(token.backup_path) == 'undefined' || token.backup_path == '') token.backup_path = '/backup';
        var pathStyle = true;
        if (typeof(token.use_path_style) != 'undefined') {
            pathStyle = token.use_path_style === true || token.use_path_style === 'true' || token.use_path_style === '1';
        }
        var pathChecked = pathStyle ? ' checked="checked"' : '';

        var rowStyle = 'display:flex;align-items:flex-start;margin:0 0 14px;';
        var labStyle = 'flex:0 0 92px;text-align:right;padding-right:12px;line-height:34px;color:#333;font-size:13px;';
        var fieldStyle = 'flex:1 1 auto;min-width:0;';
        var inpStyle = 'width:100%;box-sizing:border-box;height:34px;line-height:32px;padding:0 10px;border:1px solid #dcdfe6;border-radius:4px;font-size:13px;color:#333;background:#fff;outline:none;';
        var hintStyle = 'display:block;color:#98a1ab;font-size:12px;line-height:1.55;margin-top:5px;';
        var req = '<span style="color:#e64545;margin-right:2px;">*</span>';
        var apicon = [
            '<div class="s3cfg-wrap" style="padding:18px 22px 4px;box-sizing:border-box;max-height:calc(100vh - 200px);overflow-y:auto;overflow-x:hidden;">',
            '<div style="margin:0 0 16px;color:#5b6570;font-size:12px;line-height:1.6;background:#f5f8fa;border:1px solid #e7edf2;border-radius:6px;padding:9px 12px;">填写对象存储（S3 协议）的连接信息，点击“保存”时会自动校验连通性；带 <span style="color:#e64545;">*</span> 为必填项。</div>',

            '<div style="'+rowStyle+'">',
            '<label style="'+labStyle+'">'+req+'接入地址</label>',
            '<div style="'+fieldStyle+'">',
            '<input type="text" name="s3_endpoint" style="'+inpStyle+'" placeholder="https://s3.amazonaws.com" value="'+htmlEncode(token.endpoint)+'">',
            '<span style="'+hintStyle+'">服务接入点（Endpoint）。AWS 填 https://s3.amazonaws.com；Cloudflare R2 填 https://&lt;账户ID&gt;.r2.cloudflarestorage.com；自建 MinIO 填实际地址。</span>',
            '</div></div>',

            '<div style="'+rowStyle+'">',
            '<label style="'+labStyle+'">区域</label>',
            '<div style="'+fieldStyle+'">',
            '<input type="text" name="s3_region" style="'+inpStyle+'" placeholder="us-east-1 或 auto" value="'+htmlEncode(token.region)+'">',
            '<span style="'+hintStyle+'">存储区域（Region）。AWS 按实际区域填写；Cloudflare R2 填 auto。</span>',
            '</div></div>',

            '<div style="'+rowStyle+'">',
            '<label style="'+labStyle+'">'+req+'存储桶</label>',
            '<div style="'+fieldStyle+'">',
            '<input type="text" name="s3_bucket" style="'+inpStyle+'" placeholder="存储桶名称" value="'+htmlEncode(token.bucket)+'">',
            '<span style="'+hintStyle+'">目标 Bucket 名称，需已存在且具备读写权限。</span>',
            '</div></div>',

            '<div style="'+rowStyle+'">',
            '<label style="'+labStyle+'">'+req+'访问密钥</label>',
            '<div style="'+fieldStyle+'">',
            '<input type="text" name="s3_access_key" style="'+inpStyle+'" placeholder="Access Key ID" value="'+htmlEncode(token.access_key)+'">',
            '<span style="'+hintStyle+'">访问密钥 ID（Access Key ID）。</span>',
            '</div></div>',

            '<div style="'+rowStyle+'">',
            '<label style="'+labStyle+'">'+req+'私有密钥</label>',
            '<div style="'+fieldStyle+'">',
            '<input type="password" autocomplete="new-password" name="s3_secret_key" style="'+inpStyle+'" placeholder="Secret Access Key" value="'+htmlEncode(token.secret_key)+'">',
            '<span style="'+hintStyle+'">私有密钥（Secret Access Key）。留空表示沿用已保存的密钥。</span>',
            '</div></div>',

            '<div style="'+rowStyle+'">',
            '<label style="'+labStyle+'">备份目录</label>',
            '<div style="'+fieldStyle+'">',
            '<input type="text" name="backup_path" style="'+inpStyle+'" placeholder="/backup" value="'+htmlEncode(token.backup_path)+'">',
            '<span style="'+hintStyle+'">备份文件存放的目录前缀（相对桶根目录），默认 /backup。</span>',
            '</div></div>',

            '<div style="'+rowStyle+';margin-bottom:8px;">',
            '<label style="'+labStyle+'">访问方式</label>',
            '<div style="'+fieldStyle+'">',
            '<label style="display:inline-flex;align-items:center;height:34px;font-size:13px;color:#333;cursor:pointer;"><input type="checkbox" name="use_path_style" style="width:15px;height:15px;margin-right:8px;"'+pathChecked+'> 使用 Path-Style 访问</label>',
            '<span style="'+hintStyle+'">MinIO、R2、腾讯云 COS、Ceph 等建议勾选；AWS S3 一般可不勾选。</span>',
            '</div></div>',

            '<div style="margin-top:8px;color:#98a1ab;font-size:12px;line-height:1.6;">兼容 AWS S3、MinIO、Cloudflare R2、腾讯云 COS、阿里云 OSS、Ceph RGW 等 S3 协议对象存储，无需安装 s3fs / boto3。</div>',
            '</div>'
        ].join('');
        var _w = Math.min(660, Math.max(320, (window.innerWidth || 1024) - 40));
        _s3CfgIndex = layer.open({
            type: 1,
            area: [_w + 'px', 'auto'],
            title: 'S3 存储空间 · 账户设置',
            closeBtn: 1,
            shift: 5,
            shadeClose: false,
            resize: false,
            btn: ['保存','取消'],
            content: apicon,
            success:function(){
                $("input[name='s3_endpoint']").focus();
            },
            cancel:function(index){
                _s3CfgIndex = null;
            },
            end:function(){
                _s3CfgIndex = null;
            },
            yes:function(index,layero){
                var data = {
                    endpoint: $("input[name='s3_endpoint']").val(),
                    region: $("input[name='s3_region']").val(),
                    bucket: $("input[name='s3_bucket']").val(),
                    access_key: $("input[name='s3_access_key']").val(),
                    secret_key: $("input[name='s3_secret_key']").val(),
                    backup_path: $("input[name='backup_path']").val(),
                    use_path_style: $("input[name='use_path_style']").prop('checked')
                };
                s3Post('set_config', data, function(rdata){
                    var parsed = $.parseJSON(rdata.data);
                    if (parsed.status){
                        showMsg(parsed.msg, function(){
                            layer.close(index);
                            _s3CfgIndex = null;
                            s3List('/');
                        }, {icon:1}, 2000);
                    } else {
                        layer.msg(parsed.msg, {icon:2});
                    }
                });
            },
        });
    });
}

function s3CreateDir(){
    var _w = Math.min(420, Math.max(300, (window.innerWidth || 1024) - 40));
    layer.open({
        type: 1,
        area: [_w + 'px', 'auto'],
        title: "新建文件夹",
        closeBtn: 1,
        shift: 5,
        shadeClose: false,
        resize: false,
        btn: ['创建','取消'],
        content: '<div style="padding:18px 20px 4px;box-sizing:border-box;">'
            + '<div style="display:flex;align-items:center;">'
            + '<label style="flex:0 0 84px;text-align:right;padding-right:12px;color:#333;font-size:13px;">文件夹名称</label>'
            + '<input type="text" name="newPath" value="" placeholder="请输入文件夹名称" style="flex:1 1 auto;min-width:0;box-sizing:border-box;height:34px;line-height:32px;padding:0 10px;border:1px solid #dcdfe6;border-radius:4px;font-size:13px;color:#333;outline:none;">'
            + '</div>'
            + '<div style="margin:8px 0 0 96px;color:#98a1ab;font-size:12px;line-height:1.55;">将在当前目录下创建；名称不能包含斜杠 / 。</div>'
            + '</div>',
        success:function(){
            $("input[name='newPath']").focus().keyup(function(e){
                if(e.keyCode == 13) $(".layui-layer-btn0").click();
            });
        },
        yes:function(index,layero){
            var name = $("input[name='newPath']").val();
            if(name == ''){
                layer.msg('文件夹名称不能为空!',{icon:2});
                return;
            }
            var path = $("#myPath").val() || '/';
            s3Post('create_dir', {path:path, name:name}, function(data){
                var parsed = $.parseJSON(data.data);
                if(parsed.status) {
                    showMsg(parsed.msg, function(){
                        layer.close(index);
                        s3List(path);
                    }, {icon:1}, 2000);
                } else {
                    layer.msg(parsed.msg, {icon:2});
                }
            });
        }
    });
}

function s3DeleteFile(name, is_dir){
    var path = $("#myPath").val() || '/';
    if (is_dir === false){
        safeMessage('删除文件','删除后将无法恢复，真的要删除['+name+']吗?',function(){
            s3Post('delete_file', {filename:name, path:path}, function(rdata){
                var parsed = $.parseJSON(rdata.data);
                showMsg(parsed.msg, function(){
                    s3List(path);
                }, {icon:parsed.status?1:2}, 2000);
            });
        });
    } else {
        safeMessage('删除文件夹','删除后将无法恢复，真的要删除['+name+']吗?',function(){
            s3Post('delete_dir', {dir_name:name, path:path}, function(rdata){
                var parsed = $.parseJSON(rdata.data);
                showMsg(parsed.msg, function(){
                    s3List(path);
                }, {icon:parsed.status?1:2}, 2000);
            });
        });
    }
}

function s3UpPathLeft(){
    var UlWidth = $(".s3Con .place-input ul").width();
    var SpanPathWidth = $(".s3Con .place-input").width() - 20;
    var Ml = UlWidth - SpanPathWidth;
    if(UlWidth > SpanPathWidth ){
        $(".s3Con .place-input ul").css("left",-Ml);
    } else {
        $(".s3Con .place-input ul").css("left",0);
    }
}

function s3List(path){
    s3Post('get_list', {path:path}, function(rdata){
        var parsed = $.parseJSON(rdata.data);
        if(parsed.status === false){
            layer.msg(parsed.msg + '，请点击右上角『账户设置』进行配置', {icon:0, time:2500});
            var emptyBody = '<tr><td colspan="4" class="text-center" style="color:#999;padding:30px 0;">' + htmlEncode(parsed.msg) + '</td></tr>';
            $(".s3Con .list-list").html(emptyBody);
            $('#myPath').val(path || '/');
            return;
        }

        var mlist = parsed.data;
        var listBody = '';
        var listFiles = '';
        for(var i=0;i<mlist.list.length;i++){
            var item = mlist.list[i];
            if(item.type == null){
                listBody += '<tr><td class="cursor" onclick="s3List(\''+jsEncode((path+'/'+item.name).replace(/\/\//g,'/'))+'\')"><span class="ico ico-folder"></span><span>'+htmlEncode(item.name)+'</span></td>\
                <td>-</td>\
                <td>-</td>\
                <td class="text-right"><a class="btlink" onclick="s3DeleteFile(\''+jsEncode(item.name)+'\', true)">删除</a></td></tr>';
            } else {
                listFiles += '<tr><td class="cursor"><span class="ico ico-file"></span><span>'+htmlEncode(item.name)+'</span></td>\
                <td>'+toSize(item.size)+'</td>\
                <td>'+getS3LocalTime(item.time)+'</td>\
                <td class="text-right"><a target="_blank" href="'+htmlEncode(item.download)+'" class="btlink">下载</a> | <a class="btlink" onclick="s3DeleteFile(\''+jsEncode(item.name)+'\', false)">删除</a></td></tr>';
            }
        }
        listBody += listFiles;

        var pathLi = '';
        var tmp = path.split('/');
        var pathname = '';
        var n = 0;
        for(var i=0;i<tmp.length;i++){
            if(n > 0 && tmp[i] == '') continue;
            var dirname = tmp[i];
            if(dirname == '') {
                dirname = '根目录';
                n++;
            }
            pathname += '/' + tmp[i];
            pathname = pathname.replace(/\/\//g,'/');
            pathLi += '<li><a title="'+htmlEncode(pathname)+'" onclick="s3List(\''+jsEncode(pathname)+'\')">'+htmlEncode(dirname)+'</a></li>';
        }
        var um = 1;
        if(tmp[tmp.length-1] == '') um = 2;
        var backPath = tmp.slice(0,tmp.length-um).join('/') || '/';
        $('#myPath').val(path);
        $(".s3Con .place-input ul").html(pathLi);
        $(".s3Con .list-list").html(listBody);

        s3UpPathLeft();

        $('#backBtn').unbind().click(function() {
            s3List(backPath);
        });

        $('.s3Con .refreshBtn').unbind().click(function(){
            s3List(path);
        });
    });
}
