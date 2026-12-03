# IP Sync · Windows x64

IP Sync Windows 便携版使用与 Linux Docker 版相同的业务核心，提供文件同步、DNS 管理、文件管理、SSH 终端和 Web 管理界面。

## 全新安装

1. 从 [最新已构建安装包](https://github.com/yeqiu233/ipsync/releases/latest) 下载 Windows x64 ZIP。
2. 完整解压到可写目录，双击 `IPSync.exe`。
3. 首次启动手动设置管理员账号和密码（至少12个字符），确认后启动后台服务；账号密码保存在同目录 `.env` 中。托盘菜单「查看本地账号密码」可显示和复制本地登录信息。已有安装的账号密码不变。

无需单独安装 Docker、Python 或 .NET。若缺少 WebView2 Runtime，可使用自动打开的浏览器。默认仅监听本机地址；关闭窗口隐藏至托盘，通过托盘菜单退出可停止本地后端。

## 版本升级

**普通在线升级：** 系统设置 → 系统更新 → 检查更新 → 立即升级。公开仓库默认无需 Token；如遇 GitHub API 限流，可通过托盘菜单设置只读更新令牌。令牌默认隐藏，可切换显示；清空后保存并确认即可恢复公开访问。取消不修改配置。

**完整安装包升级：** 运行环境、启动器或升级器变化时，先退出旧程序，下载新版 ZIP 并解压到新目录，再复制原有 `.env`、`config.yaml`、`data/` 和已有的 `update-token.txt`，启动新版程序。不要覆盖新版程序文件。

Windows 完整安装包仅通过 GitHub Actions 的 [Windows portable release](https://github.com/yeqiu233/ipsync/actions/workflows/windows-release.yml) 手动触发（Run workflow，选择 main）。源码更新不再自动构建 ZIP；Releases 中的安装包可能低于当前源码版本，普通业务更新仍可在线升级。

在线升级失败时会回滚程序源码，但不会回滚数据库。升级前建议备份用户配置和数据。

Linux 安装及升级请参阅 [项目主页](../README.md)。
