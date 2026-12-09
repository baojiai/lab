Windows 安装版启动脚本

将 portable_server.py 放在安装根目录的“程序文件”目录中，与 backend、frontend、runtime、models 同级。
它在成功绑定监听地址后设置 BALANCE_ACCESS_URL 与 BALANCE_MOBILE_URL，供无需登录的 /api/access-info 返回实际地址。
默认端口被占用时，两个地址使用实际分配的端口；仅本机模式会清空手机地址。
首次登录文件在安装根目录，程序数据在“程序文件/data”。
