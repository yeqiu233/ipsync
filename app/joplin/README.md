# Joplin 可选组件（预览版）
- 先升级 IP Sync 至 1.10.50，再执行 `sudo bash /opt/wgsync/app/joplin/install.sh`。原 compose.yaml 及 Python 镜像不修改。
- 安装只构建独立 Node.js 镜像，不自动连接或同步任何目标。需要 Docker Hub、npm 下载网络。CLI 固定 3.7.1。
- 在现有 Joplin 导出完整 JEX，建议先用独立测试同步目录及测试账号验证；正式使用时填写与原客户端完全相同的同步 URL、用户名、密码。
- WebDAV (6) 与 Joplin Server (9) 各有独立 profile，不自动故障切换、不合并、不直接写同步文件。已有 profile 不允许更换 URL 或账号，允许更新密码。切换前请手动同步当前编辑。
- 初次同步须手动确认。同步成功后先核对笔记数量和正文，再选择启用编辑；当前仅 Markdown 普通非共享笔记的新建、编辑，不提供删除、标签写入、附件上传、富文本及自动同步。加密笔记仅展示提示，尚未实现主密钥输入及解密流程。
- 官方 CLI 的 Data API server 模式为实验功能。桥接进程先关闭 API 子进程再启动同步命令，完成后按需重启 API，避免同一 profile 并发使用。同步报错或未得到完成提示时禁止编辑。CLI 日志在各 profile 中；请勿将含个人内容的日志公开。
- 仅通过 Unix socket 与原容器通信，不映射任何 TCP 端口。socket 与 profile 位于 `data/joplin`，UID 10001，权限 0700/0600；配置密码可能由 CLI 存于本地，必须保护宿主机和备份。
- `sudo bash /opt/wgsync/app/joplin/install.sh status|logs|stop|start|uninstall`。卸载不删除缓存和数据。普通 IP Sync 在线升级不重构原镜像；如需更新 Joplin 组件运行代码，重新执行安装命令，仅重构独立组件。
- 本版为初步集成，实际 Docker 构建、远程同步与移动端交互尚待目标环境验证；不要直接用生产笔记作为首个测试。

- 网页支持 Markdown 源码、实时预览、分栏模式；复用 IP Sync 的安全 Markdown 渲染器，暂不加载图片资源。自动保存默认开启（停顿约 1.2 秒后写入本地 Joplin profile），不自动上传；点击立即同步后才通过官方引擎双向同步。刷新页面前如有未保存内容会提示。安装脚本增加桥接健康检查。
