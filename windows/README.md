# IP Sync · Windows x64

IP Sync Windows 便携版使用与 Linux Docker 版相同的业务核心，提供文件同步、DNS 管理、文件管理、SSH 终端和 Web 管理界面。

## 全新安装

1. 从 [最新已构建安装包](https://github.com/yeqiu233/ipsync/releases/latest) 下载 Windows x64 ZIP。
2. 完整解压到可写目录，双击 `IPSync.exe`。
3. 首次启动手动设置管理员账号和密码（至少12个字符），确认后启动后台服务；账号密码保存在同目录 `.env` 中。托盘菜单「查看账号密码」打开当前登录后端的账号管理，验证现有密码后可修改账号及密码。首次启动的本地初始密码在尚未修改时仍可在未登录状态查看。远程后端须升级至支持账号管理的版本；修改后密码以哈希保存，所有旧会话失效，重新登录即可，不需要修改配置文件。已有安装的初始登录信息不变。

无需单独安装 Docker、Python 或 .NET。若缺少 WebView2 Runtime，可使用自动打开的浏览器。默认仅监听本机地址；关闭窗口隐藏至托盘，通过托盘菜单退出可停止本地后端。

## 版本升级

**普通在线升级：** 系统设置 → 系统更新 → 检查更新 → 立即升级。公开仓库默认无需 Token；如遇 GitHub API 限流，可通过托盘菜单设置只读更新令牌。令牌默认隐藏，可切换显示；清空后保存并确认即可恢复公开访问。取消不修改配置。

**完整安装包升级：** 运行环境、启动器或升级器变化时，先退出旧程序，下载新版 ZIP 并解压到新目录，再复制原有 `.env`、`config.yaml`、`data/` 和已有的 `update-token.txt`，启动新版程序。不要覆盖新版程序文件。

Windows 完整安装包仅通过 GitHub Actions 的 [Windows portable release](https://github.com/yeqiu233/ipsync/actions/workflows/windows-release.yml) 手动触发（Run workflow，选择 main）。源码更新不再自动构建 ZIP；Releases 中的安装包可能低于当前源码版本，普通业务更新仍可在线升级。

在线升级失败时会回滚程序源码，但不会回滚数据库。升级前建议备份用户配置和数据。

Linux 安装及升级请参阅 [项目主页](../README.md)。

账号变更保存在对应后端数据目录的 `web-account.json`（盐化 PBKDF2 密码哈希及会话密钥），重启后优先于初始 `.env` 登录信息。请保护该文件并备份；不要将其纳入公开配置导出。远程账号管理推荐 HTTPS。Windows 启动器源码变更需要之后手动构建或更新完整 Windows 客户端；普通源码更新不会替换已运行的 EXE。

升级到账号管理版本并修改账号后，不要降级到不识别 `web-account.json` 的旧后端版本，否则旧版仍可能使用初始 .env 登录信息。首次启动和灾难恢复的初始配置应保持私密。

### 本地 WPS 编辑

安装 Windows 版 WPS Office 后，客户端会优先使用 WPS 打开原先由 ONLYOFFICE 处理的文档（CSV 仍可选择内置表格或本地 WPS）。网页端仍使用配置的 ONLYOFFICE。WPS 每次将文档保存到磁盘后，客户端检测稳定修改并通过单文件授权校验、回传原存储。可在系统托盘的「本地 WPS 文档」查看状态、立即回传或结束同步。原文件被其他操作修改、授权过期或格式不匹配时停止覆盖，保留 `data/wps-edits` 中的本地副本。退出客户端将停止自动回传。PDF、Word、Excel、PPT 需要对应 WPS 组件；旧模板及宏格式只读，WebDAV 无安全写入条件时也只读。
