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

在 **高级设置 → 网盘配置** 添加独立连接，在配置页点击「打开文件」，或从 **文件管理 → 网盘文件** 进入。无需部署 AList，也不使用 WebDAV。

### 账号网页登录与一键导入

三家均使用自己的网页登录状态，无需开放平台应用、AList 或 WebDAV。

1. 在「网盘配置」下载 Chrome / Edge 授权助手 ZIP 并解压，打开浏览器扩展管理页，开启开发者模式，加载解压后的 **IPSync-Netdisk-Auth** 目录（只需安装一次）。
2. 在 IP Sync 添加或编辑连接，选择百度、天翼或夸克网盘。在[百度网盘](https://pan.baidu.com/)、[天翼云盘](https://cloud.189.cn/)或[夸克网盘](https://pan.quark.cn/)官网正常使用账号密码、扫码、验证码等方式登录。
3. 回到原 IP Sync 配置弹窗，点击浏览器扩展栏的「IP Sync 网盘授权助手」，核对显示的 IP Sync 地址及网盘，明确确认后点击「读取登录态并填入配置」。
4. 保存连接、测试连接。已有网页登录状态可直接执行第 3 步；失效后重新正常登录并导入。也可以继续手动粘贴网页 Cookie。

百度默认根路径为 /，天翼默认个人云盘根 ID 为 -11，夸克默认根 ID 为 0。V1.14.37 保存的百度开放平台 Token 不再使用，请编辑旧连接重新导入 Cookie；旧应用凭据在重新保存时移除。

三家均使用网页接口兼容驱动（试验功能，非平台公开合作 API），可能因登录期限、会员权益或平台更新失效。授权助手只在用户明确点击时读取所选网盘 API 域名适用的 Cookie，不读取密码、不自动提交、不在后台监听、不把 Cookie 发给第三方。凭据只保存在当前 IP Sync 服务端独立配置文件中，公网使用建议启用 HTTPS；请不要在聊天或公开页面分享 Cookie。

本期支持目录浏览、新建文件夹、改名、移动、删除和单文件下载。异步操作由网盘服务端处理，提交后刷新确认；删除与恢复遵循网盘自身规则。暂不支持网盘文件夹打包下载、上传、在线编辑、跨盘传输、自动同步或备份任务，也不将这些独立连接加入通用配置导出。
