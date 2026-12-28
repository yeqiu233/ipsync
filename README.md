# IP Sync

IP Sync 是一款面向日常运维的轻量级文件同步与服务器管理工具，支持 Linux Docker 部署和 Windows x64 便携版，提供统一的 Web 管理界面。

- **任务同步与 DNS 管理**：定时同步 IP、表格及文件，管理 Cloudflare DNS 记录，查看任务状态和优选统计。
- **文件与服务器管理**：支持本地、WebDAV、GitHub、FTP / FTPS / SFTP，提供文件传输、在线编辑、SSH 终端及快速命令。
- **万物同源**：支持压缩上传、单向同步与双向同步。
- **界面与配置**：支持多实例切换、紧凑布局、移动端适配、自定义布局及配置备份恢复。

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


## 网盘配置（第一期，手动文件管理）

在 **高级设置 → 网盘配置** 添加独立连接，从 **文件管理 → 存储空间 → 网盘** 选择账号，或点击文件管理顶部「网盘文件」/ 配置页「打开文件」，均进入统一文件管理工作区。无需部署 AList，也不使用 WebDAV。

配置页采用品牌卡片，桌面默认四列三行，每页最多十二个连接，窄屏自适应列数；直接查询各网盘账号（天翼个人云）的总容量、已用及可用空间；查询失败时显示不可用或上次记录，不以估算代替。可从卡片刷新容量、打开文件、编辑授权或查看已保存的登录凭据。Cookie 模式显示实际 Cookie，百度 OpenList 模式显示 Access Token / Refresh Token，不会生成网页 Cookie。凭据默认隐藏，只在 IP Sync 网页登录后按需显示，远程访问须使用 HTTPS。

### 网盘授权（OpenList 兼容方式）

打开「高级设置 → 网盘配置 → 添加网盘」，按提供商选择对应授权：

- **百度网盘**：默认选择 OpenList 公共授权，打开所选全球站或国内站的 OpenList 令牌工具，选择百度网盘验证登录、使用 OpenList 提供的参数，完成百度授权后将 Refresh Token 粘贴回 IP Sync 并保存。不需要申请自己的百度开发者应用。IP Sync 仅向用户选定的 OpenList HTTPS 服务请求令牌续期，文件操作直接使用百度开放平台文件接口，不采用破解下载方式。原有百度网页 Cookie 可继续使用，旧版私有应用令牌不会被发送到 OpenList；百度及天翼不再提供内置扫码登录。
- **天翼云盘**：支持账号密码登录及手动 Cookie。账号密码按天翼官网发布的登录公钥在浏览器内加密提交，不存储网盘密码；如官网要求进一步验证码或设备验证，请先在官网完成验证后填写网页 Cookie。
- **夸克网盘**：使用与 OpenList 夸克普通驱动相同的网页登录 Cookie，支持在 IP Sync 弹窗扫码获取，或者官网登录后手动填写完整 Cookie；不使用仅浏览/下载的 TV 驱动。

百度默认根路径为 /，天翼默认个人云盘根 ID 为 -11，夸克默认根 ID 为 0。现有连接不会因升级被自动改写，编辑选择新的授权方式重新授权即可切换。

凭据只在用户保存后进入服务端独立配置文件；网页登录会话临时绑定当前 IP Sync 登录会话和连接，取消、注销或过期后清理。OpenList 公共授权使用其 [官方令牌获取工具](https://api.oplist.org/) 和 [文档所列在线刷新接口](https://doc.oplist.org/guide/drivers/baidu)，请勿将使用自己应用的刷新令牌误填到该模式。公网访问 IP Sync 请启用 HTTPS，不要共享二维码、Token、Cookie 或未脱敏日志。网盘自身认证和网页接口可能随平台更新而变化。

夸克二维码使用本地 MIT 许可的 [qrcode-generator 1.4.4](https://github.com/kazuhikoarase/qrcode-generator) 生成，天翼浏览器端公开密钥加密使用本地 MIT 许可的 [JSEncrypt 3.5.4](https://github.com/travist/jsencrypt)。不向第三方发送天翼或夸克的登录密码或 Cookie。

统一文件管理窗口支持目录浏览、当前目录名称搜索、收藏、新建文件夹、改名、同一网盘内移动、删除和单文件下载。异步操作由网盘服务端处理，提交后刷新确认；删除与恢复遵循网盘自身规则。暂不支持网盘文件夹打包下载、上传、在线编辑、跨盘传输、自动同步或备份任务，也不将这些独立连接加入通用配置导出。
