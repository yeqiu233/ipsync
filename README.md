# IP Sync

IP Sync 是一款面向日常运维的轻量级文件同步与服务器管理工具，支持 Linux Docker 部署和 Windows x64 便携版，提供统一的 Web 管理界面。

- **任务同步与 DNS 管理**：定时同步 IP、表格及文件，管理 Cloudflare DNS 记录，查看任务状态和优选统计。
- **文件与服务器管理**：支持本地、WebDAV、GitHub、FTP / FTPS / SFTP，提供文件传输、在线编辑、SSH 终端及快速命令。
- **万物同源**：支持本地、服务器、WebDAV、GitHub、原生网盘间的压缩上传、单向同步与双向同步。
- **界面与配置**：支持多实例切换、紧凑布局、移动端适配、自定义布局及配置备份恢复。手机端概览、优选统计、任务管理、DNS 和万物同源支持自然纵向滚动、可选分页，文件及状态行高随内容自适应；文件管理、设置及编辑弹窗随屏幕宽度和可用高度调整，桌面版保留原有紧凑布局。

[最新已构建 Windows 安装包](https://github.com/yeqiu233/ipsync/releases/latest)

## 全新安装

### Linux · Docker

环境要求：Linux、Docker（含 Compose v2）、Git、Python 3.10+、systemd。以下使用 `/opt/wgsync` 作为安装目录。

在宿主机执行：

```bash
sudo mkdir -p /opt
cd /opt
sudo git clone https://github.com/yeqiu233/ipsync.git wgsync
cd wgsync
sudo cp .env.example .env
sudo chmod 600 .env
sudo nano .env
```

设置 `WEBUI_PASSWORD`（至少 12 个字符），默认用户名为 `admin`。保存后执行：

```bash
sudo mkdir -p data
sudo chown -R 10001:10001 data
sudo docker compose up -d --build
sudo bash updater/install.sh "$PWD"
```

安装升级服务时，按提示输入 GitHub 只读 Token（仓库 Contents 读取权限）；Token 独立保存在宿主机，不进入容器。

默认管理地址：`http://127.0.0.1:8080`。端口可在 `.env` 中修改，远程访问建议使用 HTTPS 反向代理或 SSH 隧道。

### Windows · x64

1. 打开 [最新已构建安装包](https://github.com/yeqiu233/ipsync/releases/latest)，下载 Windows x64 ZIP。
2. 完整解压至可写目录，双击 `IPSync.exe`。
3. 首次启动会生成管理员账号 `admin` 和随机密码，保存在同目录的 `.env` 文件中。

无需单独安装 Docker、Python 或 .NET。若缺少 WebView2 Runtime，可使用浏览器访问本地管理界面。Windows 版默认仅监听本机地址。

## 版本升级

### 在线升级（Linux / Windows）

进入 IP Sync 管理界面，打开 **系统设置 → 系统更新 → 检查更新 → 立即升级**。

升级前保存配置并关闭正在编辑的文件窗口。普通源码更新会自动替换程序、重启服务、执行健康检查，失败时回滚程序源码。原有用户配置和数据不参与源码覆盖，数据库不随程序回滚。更新仅允许升级至更高版本。

Linux 普通升级无需重建 Docker 镜像；Windows 普通升级无需重新下载完整安装包。源码版本可以高于 Releases 中的 Windows 安装包版本，新安装后可通过在线升级获取兼容的最新源码。

Windows 完整安装包仅手动构建：在 GitHub Actions 中选择 [Windows portable release](https://github.com/yeqiu233/ipsync/actions/workflows/windows-release.yml) → Run workflow → main → Run workflow。构建及冒烟测试成功后自动发布 ZIP 和 SHA256。日常源码提交和版本号变更不再自动构建安装包。

### Linux · 升级服务未配置或需要修复

仅在升级服务未安装、提示服务版本过旧或版本说明明确要求时，在宿主机执行以下命令。脚本会识别原部署目录并复用已有 Token；没有 Token 时会提示输入。

```bash
sudo bash <<'IPSYNC'
set -euo pipefail
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
git clone --depth 1 --branch main https://github.com/yeqiu233/ipsync.git "$TMP/source"
bash "$TMP/source/updater/install.sh"
IPSYNC
```

若无法自动识别部署目录，可在最后一条命令末尾显式传入原安装目录，例如 `/opt/wgsync`。

### Windows · 完整安装包升级

仅当运行环境、启动器或升级器发生变化，需要更换完整包时：

1. 通过托盘菜单退出旧程序。
2. 下载 [最新 Windows x64 安装包](https://github.com/yeqiu233/ipsync/releases/latest)，解压到新目录。
3. 将旧目录中的 `.env`、`config.yaml`、`data/` 及已有的 `update-token.txt` 复制到新目录。
4. 运行新版 `IPSync.exe`，确认正常后再清理旧程序。

请勿使用旧版程序文件覆盖新版程序。建议升级前备份配置与数据。


## 网盘配置（原生文件管理）

在 **高级设置 → 网盘配置** 添加独立连接，从 **文件管理 → 存储空间 → 网盘** 选择账号，或点击文件管理顶部「网盘文件」/ 配置页「打开文件」，均进入统一文件管理工作区。无需部署 AList，也不使用 WebDAV。

配置页采用品牌卡片，桌面默认四列三行，每页最多十二个连接，窄屏自适应列数；直接查询各网盘账号（天翼个人云）的总容量、已用及可用空间；查询失败时显示不可用或上次记录，不以估算代替。进入配置页及翻页不自动查询容量，显示本次页面会话中最近一次手动刷新结果；可点击卡片或「刷新容量」主动查询。可打开文件、编辑授权或查看已保存的登录凭据。Cookie 模式显示实际 Cookie，百度 OpenList 模式显示 Access Token / Refresh Token，不会生成网页 Cookie；可在更多操作中打开百度官方登录并独立补充、验证、查看和清除同一账号的网页 Cookie，不影响原有令牌。浏览器的跨域 HttpOnly Cookie 不会经 OAuth 或官方网页登录弹窗自动返回第三方网页。凭据默认隐藏，只在 IP Sync 网页登录后按需显示，远程访问须使用 HTTPS。

### 网盘授权（OpenList 兼容方式）

打开「高级设置 → 网盘配置 → 添加网盘」，按提供商选择对应授权：

- **百度网盘**：默认选择 OpenList 公共授权，打开所选全球站或国内站的 OpenList 令牌工具，选择百度网盘验证登录、使用 OpenList 提供的参数，完成百度授权后将 Refresh Token 粘贴回 IP Sync 并保存。不需要申请自己的百度开发者应用。IP Sync 仅向用户选定的 OpenList HTTPS 服务请求令牌续期，文件操作直接使用百度开放平台文件接口，不采用破解下载方式。原有百度网页 Cookie 可继续使用，旧版私有应用令牌不会被发送到 OpenList；百度及天翼不再提供内置扫码登录。
- **天翼云盘**：支持账号密码登录及手动 Cookie。账号密码按天翼官网发布的登录公钥在浏览器内加密提交，不存储网盘密码；如官网要求进一步验证码或设备验证，请先在官网完成验证后填写网页 Cookie。
- **夸克网盘**：使用与 OpenList 夸克普通驱动相同的网页登录 Cookie，支持在 IP Sync 弹窗扫码获取，或者官网登录后手动填写完整 Cookie；不使用仅浏览/下载的 TV 驱动。

百度默认根路径为 /，天翼默认个人云盘根 ID 为 -11，夸克默认根 ID 为 0。现有连接不会因升级被自动改写，编辑选择新的授权方式重新授权即可切换。

凭据只在用户保存后进入服务端独立配置文件；网页登录会话临时绑定当前 IP Sync 登录会话和连接，取消、注销或过期后清理。OpenList 公共授权使用其 [官方令牌获取工具](https://api.oplist.org/) 和 [文档所列在线刷新接口](https://doc.oplist.org/guide/drivers/baidu)，请勿将使用自己应用的刷新令牌误填到该模式。公网访问 IP Sync 请启用 HTTPS，不要共享二维码、Token、Cookie 或未脱敏日志。网盘自身认证和网页接口可能随平台更新而变化。

夸克二维码使用本地 MIT 许可的 [qrcode-generator 1.4.4](https://github.com/kazuhikoarase/qrcode-generator) 生成，天翼浏览器端公开密钥加密使用本地 MIT 许可的 [JSEncrypt 3.5.4](https://github.com/travist/jsencrypt)。不向第三方发送天翼或夸克的登录密码或 Cookie。

统一文件管理窗口接入原生网盘适配器和统一传输中心，支持目录浏览、递归/高级搜索、收藏、新建文件及目录、重命名（含批量）、同盘和跨盘复制/移动、上传、文件与文件夹/批量 ZIP 下载、文本和文档编辑、媒体及图片预览、压缩解压、文件哈希/对比、IP Sync 分享和回收站。跨盘复制先验证目标 SHA-256；跨盘目录移动保留源端恢复副本。同名目标默认不覆盖，编辑先上传校验再保留原文件恢复副本。直接删除及清理 IP Sync 回收站由网盘服务商处理；目录按用户确认的顶层 ID 原生执行（含当时的全部子项），不为删除递归统计，是否可从服务商回收站恢复以其规则为准。压缩源数据以分块流式读取，已压缩音乐/视频格式直接存储；完整解压先在独立目录上传并校验，然后发布完成的文件夹。不同网盘服务商的锁独立。百度不支持真正的零字节文件，新建文本时输入初始内容。提供商 API、权限、会员限制仍会影响实际功能，不绕过网盘限制。

### 网盘音视频播放

智能播放优先尝试提供商返回的无需账号凭据、支持字节范围读取的 HTTPS 文件直链；不能直连时自动选择 IP Sync 流式中转。中转仅访问原生网盘所需的 Range，不再完整下载到服务端临时目录，支持浏览器原画播放及拖动（取决于提供商是否支持范围请求）。需要账号 Cookie、Access Token 或定制请求头的地址不会直接提供给浏览器。天翼已知下载域名的 HTTP 跳转会尝试 HTTPS（不回退明文），可信服务商返回的其他公网 CDN 跳转通过 DNS 公网校验、固定 IP 和 TLS 主机名校验后使用服务端代理，不发送账号凭据。失败仅提示经过脱敏的域名和原因。浏览器不支持的编码可尝试兼容播放或使用 VLC 等外部播放器。原生网盘超过 2 GiB 的视频采用流式兼容转码，不需要全文件暂存，暂不支持任意拖动；需要拖动时使用原画或外部播放器。原画范围请求单段最多 32 MiB；不绕过网盘会员、授权或下载限制。

### 网盘音乐、图片与文档

原生音乐接入统一队列、顺序/随机播放、最小化播放和外部播放器；支持 WAV、MP3、AAC、FLAC 等原声及 APE、WMA 等兼容解码，浏览器不支持的音频可变换为通用 Opus。网盘图片使用统一缩略图、相册、缩放、旋转、全屏与下载原图。CSV 默认表格编辑；XLSX 已配置 ONLYOFFICE 则使用完整编辑器，未配置时提供原生多工作表编辑，复杂格式以 ONLYOFFICE 为准；旧 XLS/XLSM 保留基础只读或外部编辑。PDF 使用 PDF.js，DOCX/PPTX 采用基础预览或 ONLYOFFICE。文件读取和保存核对所选网盘项目及连接版本。

### 万物同源接入网盘

在压缩上传、单向同步或双向同步任务的「存储连接与路径」中选择「网盘」，再选择已授权账号，浏览并选定文件或文件夹作为源端或目标端。网盘通过轮询检测变更，文件读写和备份使用原生接口并校验内容，不依赖 WebDAV。网盘服务商接口、认证状态、容量与限速仍会影响任务；先以小范围任务验证再启用定时运行。已绑定的网盘连接若更换授权或根目录，需重新核对并新建任务。同一服务商不同连接暂不能放进同一个任务；网盘源端不支持自动清理，恢复目标仍为本地或 SFTP VPS。

### 在线终端命令式删除

在线终端的文件面板选择项目并点击「删除」，可选「rm -rf 删除」。核对显示的实际路径并明确确认后，从当前 SSH 连接执行命令式递归删除；不会进入 IP Sync 回收站，不跨文件系统，不自动重试。普通文件管理和默认回收站删除方式保留。远程服务器须支持对应 GNU stat/rm 安全参数。
