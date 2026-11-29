# Windows x64 便携版

下载 GitHub Releases 的 Windows ZIP，完整解压到可写目录（不要直接在压缩包内运行），双击 IPSync.exe。首次启动生成管理员账号 admin 和随机密码，保存在同目录 .env；请妥善保管。无需 Docker、Python 或 .NET 的独立安装。WebView2 Runtime 如未安装，可使用自动打开的浏览器，或从微软安装运行库。关闭窗口隐藏到托盘，右键退出停止后端。仅绑定 127.0.0.1 的随机端口；远程分享、反代与 ONLYOFFICE 回调需要另行适配，不对外提供服务。

配置和数据：.env、config.yaml、data/（含 web-config.yaml、日志、数据库）请勿覆盖。新安装默认无任务。Windows 文件 ACL 保护取决于解压目录权限，推荐个人用户目录。SFTP 依赖已内置。程序未做商业代码签名。

在线更新：公开仓库默认无需令牌；如遇 GitHub API 限流，可在托盘菜单「更新令牌设置」输入只读令牌（保存在 update-token.txt，明文，请限制目录权限）。系统更新使用同一仓库 main 分支，业务源码升级自动停服务、替换 app/、健康检查，失败恢复 app.previous。运行环境、Windows 启动器或升级器变化需要下载新的完整 ZIP；先退出旧程序，再在新目录复制原 .env、config.yaml、data/ 和 update-token.txt，勿覆盖新程序文件。更新仅操作程序文件，不回退用户数据库。

构建：Windows x64，Python 3.12、.NET 8 SDK，运行 powershell -ExecutionPolicy Bypass -File windows/build.ps1。GitHub Actions 构建后执行后端登录、版本、状态和 Host 检查，成功后发布 ZIP 及 SHA256。完整 WebView2 UI、远端存储与同步实测仍需验证。Linux Docker 版不变。

## 手动发布 Windows 完整包

日常业务源码提交不会触发 Windows 构建；启动器或构建配置变更会自动触发完整包构建。需要发布完整包时，进入 GitHub Actions → Windows portable release → Run workflow，选择 main 分支并执行。构建成功后，按该次提交中的 version.json 版本发布 ZIP 与 SHA256 至 Releases。未手动构建的版本仍可通过源码在线升级（运行环境与启动器兼容时）。

## 免构建更新架构

`IPSync.exe` 仅负责桌面窗口和启动 `runtime/python.exe`；`windows/host.py` 独立负责更新和进程管理。`app/` 是 Windows 与 Docker 共用的业务源码（含前端资源），按 GitHub main 的固定提交下载并整体替换，跳过中间版本也无需重新构建。`.env`、`config.yaml`、`data/` 不参与覆盖。更新失败回退程序源码，不回退数据库。依赖、启动器或监督程序变化仍需要一次完整包更新。普通源码发布不触发 Windows 构建。

## 品牌图标
构建时由 generate_icons.py 生成多尺寸 ICO 和透明 PNG 素材，EXE、窗口及托盘使用统一品牌标识。网页侧栏与登录标识跟随五种主题和明暗模式；浏览器 Favicon 保持统一品牌配色。原生图标变更需手动构建一次 Windows 完整包。

V1.11.5：修复 Windows 临时配置文件被占用导致保存、导入和连接测试失败；更新器读取默认 GitHub 连接的代理模式，保留固定本地端口，避免重启后浏览器偏好丢失。升级器本身变更需要退出程序后替换 windows/host.py 或安装新的完整包。

多后端：实例名称及根地址保存于各后端 `data/instances.json`，同一后端不同设备登录自动加载。跨后端切换时可确认接收名单，不传递凭据；Windows 使用 WebView2 原生导航通道在客户端内打开已信任后端。启动器更新需退出旧客户端并使用新版完整 Windows 包，保留 `.env`、`data/` 及用户配置。127.0.0.1 地址仅对运行该本地后端的电脑有效。

V1.12.44：后端首次授权保存至 data/desktop-trusted-backends.json，已授权地址切换不重复确认。改善 GitHub 返回非 JSON 或无效 ZIP、升级期间服务重启与状态文件读取错误的诊断。升级器或启动器变更需使用完整包。
