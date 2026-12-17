#!/bin/bash
PATH=/bin:/sbin:/usr/bin:/usr/sbin:/usr/local/bin:/usr/local/sbin:~/bin
export PATH

curPath=`pwd`
rootPath=$(dirname "$curPath")
rootPath=$(dirname "$rootPath")
serverPath=$(dirname "$rootPath")

sys_os=`uname`

Install_App()
{
	mkdir -p ${serverPath}/backup_s3
	chmod 700 ${serverPath}/backup_s3
	if [ -f ${serverPath}/backup_s3/cfg.json ]; then
		chmod 600 ${serverPath}/backup_s3/cfg.json
	fi
	echo "${1}" > ${serverPath}/backup_s3/version.pl
	echo '安装完成'
}

Uninstall_App()
{
	rm -rf ${serverPath}/backup_s3
}

action=$1
if [ "${1}" = 'install' ];then
	Install_App $2
else
	Uninstall_App $2
fi
