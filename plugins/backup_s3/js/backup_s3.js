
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

// 帐户设置
function s3Config(){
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

        var apicon = '<div class="bingfa mtb15" style="padding-bottom:0px;">\
            <p>\
                <span class="span_tit">Endpoint：</span>\
                <input placeholder="如 https://s3.amazonaws.com 或 https://<账户ID>.r2.cloudflarestorage.com" style="width: 360px;" type="text" name="s3_endpoint" value="'+htmlEncode(token.endpoint)+'"> *服务接入点地址\
            </p>\
            <p>\
                <span class="span_tit">Region：</span>\
                <input placeholder="如 us-east-1 / auto" style="width: 200px;" type="text" name="s3_region" value="'+htmlEncode(token.region)+'"> *区域，R2 可填 auto\
            </p>\
            <p>\
                <span class="span_tit">Bucket：</span>\
                <input placeholder="请输入存储桶名称" style="width: 200px;" type="text" name="s3_bucket" value="'+htmlEncode(token.bucket)+'"> *存储桶名称\
            </p>\
            <p>\
                <span class="span_tit">Access Key：</span>\
                <input placeholder="请输入 Access Key" style="width: 200px;" type="text" name="s3_access_key" value="'+htmlEncode(token.access_key)+'"> *访问密钥 ID\
            </p>\
            <p>\
                <span class="span_tit">Secret Key：</span>\
                <input placeholder="请输入 Secret Key" style="width: 200px;" type="password" autocomplete="new-password" name="s3_secret_key" value="'+htmlEncode(token.secret_key)+'"> *私有访问密钥\
            </p>\
            <p>\
                <span class="span_tit">存储位置：</span>\
                <input placeholder="请输入存储路径" style="width: 200px;" type="text" name="backup_path" value="'+htmlEncode(token.backup_path)+'"> *相对于桶根目录的路径，默认 /backup\
            </p>\
            <p>\
                <span class="span_tit">路径风格：</span>\
                <input style="width: 20px; vertical-align:middle;" type="checkbox" name="use_path_style"'+pathChecked+'> 使用 Path-Style 访问（MinIO/R2/COS 等建议勾选；AWS S3 可按需取消）\
            </p>\
            <p style="color:#999;font-size:12px;">支持 AWS S3、MinIO、Cloudflare R2、腾讯云 COS、Ceph RGW 等 S3 协议对象存储，无需安装 s3fs/boto3。</p>\
        </div>';
        layer.open({
            type: 1,
            area: "680px",
            title: "S3存储空间帐户设置",
            closeBtn: 1,
            shift: 5,
            shadeClose: false,
            btn: ['确定','取消'],
            content:apicon,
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
    layer.open({
        type: 1,
        area: "400px",
        title: "创建目录",
        closeBtn: 1,
        shift: 5,
        shadeClose: false,
        btn: ['确定','取消'],
        content:'<div class="bingfa bt-form c6" style="padding-bottom: 10px;">\
                    <p>\
                        <span class="span_tit">目录名称：</span>\
                        <input style="width: 200px;" type="text" name="newPath" value="">\
                    </p>\
                </div>',
        success:function(){
            $("input[name='newPath']").focus().keyup(function(e){
                if(e.keyCode == 13) $(".layui-layer-btn0").click();
            });
        },
        yes:function(index,layero){
            var name = $("input[name='newPath']").val();
            if(name == ''){
                layer.msg('目录名称不能为空!',{icon:2});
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
            showMsg(parsed.msg, function(){
                s3Config();
            }, {icon:2}, 2000);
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
