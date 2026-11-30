# IP Sync V1.11.4

多后端管理（网页版）：侧栏与主页面提供当前实例名称、地址及切换入口，可新增、修改、移除自有 IP Sync 实例。切换在当前浏览器标签页导航到目标实例，沿用目标独立会话及全部功能；不会通过管理端代理远程账号或任务。各实例升级到本版后可双向切换，首次传递实例列表时须确认导入；列表保存在当前浏览器各实例的本地存储，传递仅包含名称与地址（URL 片段，不含密码、Token 或配置）。仅支持站点根地址，HTTPS 推荐。切换会保存当前配置、阻止正在进行的文件传输，并提示关闭其他编辑、终端、文件窗口；不停止后端任务。不是集中汇总状态、跨后端批量执行或共享数据库。Windows EXE 外部地址仍按原启动器打开浏览器，本次不构建完整包。

Windows x64 便携版：独立 WebView2 窗口，内置 Python 运行环境，复用现有核心源码。GitHub Actions 仅在手动触发后于 Windows 环境完成构建及后端登录测试并发布 ZIP（解压后运行 IPSync.exe）。参见 [Windows 使用说明](windows/README.md)。Linux Docker 部署及依赖保持不变。

全新 1.11 系列正式版本。专注于文件管理、同步任务、DNS 管理、服务器管理与在线终端，延续现有配置与部署方式，支持在线升级，无需重新构建原运行镜像。

文件管理与 SSH 文件管理：触屏长按文件、文件夹或空白区打开原右键菜单，取消触屏拖拽移动，保留菜单移动、批量操作和音乐队列；鼠标拖拽与右键保持原样，短按及滑动滚动不受影响。

文件管理：音乐播放器支持多选加入播放队列、顺序/随机播放、自动下一首、上一首/下一首、移除和清空队列；最小化后继续播放并更新当前曲名。随机播放每轮不重复，播放完毕停止；播放模式记忆，队列仅在当前页面会话保留。视频播放不变。

主机管理与快速命令表头支持点击排序，默认名称升序，排序状态自动保存，先过滤排序再分页；DNS IP 分组记录及运行日志采用相同表头，日志默认时间降序。排序仅影响显示，不改变配置、勾选对象或拖拽任务顺序。

主机管理：名称列置于首个数据列，支持勾选后批量检测连接，逐项显示结果；首次 SSH 主机密钥验证仍需人工确认。

弹窗位置、宽高、最大化与命令输入框高度按窗口类型记录，拖动结束、关闭及页面离开时保存；移动端自动适配屏幕。

WebDAV 最大下载使用整数 GB（1 GB = 1024 MiB），默认 5，0 表示不限；旧配置 30 MB 迁移至 5 GB，其他旧值向上取整。文件管理、在线预览、编辑、分享及服务器传输不再使用固定的 MB 文件上限；WebDAV 下载仍遵循此显式配置。GitHub 原 1000000 字节默认值按不限处理，自定义非默认配置仍有效。远端服务限制、当前可用内存/磁盘、压缩包结构与安全校验仍适用。下载采用临时文件分块输出，部分跨协议复制/编辑仍需缓冲文件。

## 界面自动保存

命令编辑框高度、弹窗位置及尺寸、文件窗口布局、常用分页与折叠状态在操作完成后自动记录于当前浏览器。终端外观和布局设置修改完成后自动应用与保存。任务、DNS 等业务配置继续通过服务端校验及持久化；需要确认的执行、删除和安全操作仍须明确确认。临时命令内容、会话凭据不写入界面布局存储。

## 首次安装

宿主机需要 Linux、Docker Compose v2、Git、Python 3.10+、systemd。使用有权访问私有仓库的账号：

```bash
cd /opt
git clone https://github.com/yeqiu233/ipsync.git wgsync
cd wgsync
cp .env.example .env
chmod 600 .env
nano .env
mkdir -p data
sudo chown -R 10001:10001 data
docker compose up -d --build
sudo bash updater/install.sh "$PWD"
```

在 `.env` 中设置 `WEBUI_PASSWORD`（至少12字符）；默认用户名 admin，默认管理地址 `http://127.0.0.1:8080`。首次安装升级服务输入本仓库 Contents 只读 Token。远程访问使用 HTTPS 反代或 SSH 隧道。

## 已有部署首次接入 / V1.9.17 升级服务迁移

V1.9.17 的宿主机服务包含定时检查逻辑，必须更新一次。保存并关闭文件编辑窗口，在宿主机以 root 执行：

```bash
bash <<'IPSYNC'
set -euo pipefail
umask 077
if [[ -s /etc/ipsync-updater/token ]]; then
  IPSYNC_UPDATE_TOKEN=$(cat /etc/ipsync-updater/token)
else
  read -rsp 'GitHub 只读 Token: ' IPSYNC_UPDATE_TOKEN </dev/tty; echo
fi
export IPSYNC_UPDATE_TOKEN LC_ALL=C
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"; unset IPSYNC_UPDATE_TOKEN' EXIT
cat > "$TMP/askpass" <<'ASK'
#!/bin/sh
case "$1" in *Username*) echo yeqiu233;; *Password*) echo "$IPSYNC_UPDATE_TOKEN";; *) exit 1;; esac
ASK
chmod 700 "$TMP/askpass"
GIT_TERMINAL_PROMPT=0 GIT_ASKPASS="$TMP/askpass" GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null git -c credential.helper= clone --depth 1 --branch main https://github.com/yeqiu233/ipsync.git "$TMP/source"
bash "$TMP/source/updater/install.sh"
IPSYNC
```

自动识别部署目录、复用已保存的 Token，升级程序并同步宿主机服务。V1.9.15/16 也可直接接入。两个宿主机分别执行一次。

## 后续升级

侧栏系统设置 → **系统更新 → 检查更新 → 立即升级**。仅手动检查、手动确认升级；自动备份、重启、健康检查及失败回滚。成功后刷新页面，原有配置和数据不覆盖。普通源码更新不重建镜像；运行环境或升级协议变化需按对应版本说明操作。

## 服务器管理

系统设置 → VPS 配置，添加 FTP / 显式 FTPS / SFTP 连接并测试，再从文件管理选择服务器。普通同步任务的源文件可点「服务器」选择；DNS 任务可选择「服务器表格」。同步目标仍沿用 GitHub/WebDAV/本地。SFTP 组件按需安装到 data/python-packages，无需重建镜像；需要访问 PyPI 且平台有兼容 wheel。请使用隔离根目录的专用账号，SFTP 首次检测连接时确认信任服务器，后续自动校验主机密钥。FTP 明文只用于可信内网。服务器文件单次读取上限 100 MiB；服务器目录暂只支持复制、不支持递归移动。服务器外链默认关闭，确认账号已隔离根目录后可启用。服务器连接独立保存在 data/server-connections.json（权限受限、未加密），不随普通配置导出。

## 网络命令库

快速命令支持从 [TLDR Pages](https://github.com/tldr-pages/tldr) 在线查询 Linux / 通用命令示例（CC BY 4.0，优先中文，英文回退）。首次查询需要 IP Sync 服务端能访问 raw.githubusercontent.com，结果短期缓存。导入仅保存命令，不自动执行；请检查示例参数。独立命令可逐行拆分，复杂脚本请整体保存。

文件管理：万物互传支持两个独立存储空间双向传输，默认复制；本空间移动可选择目标目录或拖拽到文件夹，复制后可粘贴至目标目录。同名目标不覆盖，同目录复制会生成副本名称。

### 万物同源（V1.12.0）

- 压缩上传：服务器源生成 TAR.GZ，GitHub、WebDAV、本地源生成 ZIP；指定目标文件名，手动执行，不覆盖已有压缩包。
- 单向 / 双向：后台独立于页面运行，内容哈希基线持久化；首次同名异内容及双端同时修改默认提示冲突。默认不传递删除；启用删除后仍不会递归删除整个目录。
- 本地范围：data/local-tables、data/unified-files；可用宿主环境变量 IPSYNC_UNIFIED_LOCAL_ROOT 指定附加目录（Docker 需挂载目录）。
- 轮询最短 2 秒，涉及 GitHub 最短 60 秒；每端每轮最多 1000 项、128 MiB。任务保存在 data/unified-sync.json，重启后继续。压缩在 IP Sync 后端执行，暂不调用远程服务器 tar 命令。

## 视频兼容播放（V1.12.85）

视频优先原画播放，浏览器无法解码时自动准备 WebM（VP8/Opus），也可手动点击「兼容播放」。FFmpeg 优先使用后端 PATH 中的可执行文件，否则按需从 PyPI 安装固定版本 imageio-ffmpeg 轮子到 data/python-packages，Windows 与 Docker 均适用，无需重新构建镜像或安装新版启动器。首次需后端能访问 PyPI 且平台有兼容 wheel；安装失败可在后端提供 FFmpeg 或使用外部播放器。兼容模式先读取并转码，再支持进度拖动，分辨率不超过1280×720，最多2 GiB源文件、两个兼容视频窗口，单次转换最多30分钟；不是实时转码。缓存位于 data/.ipsync-media-preview-cache，关闭或过期时清理，启动时清理残留；原文件不变。原画播放不受兼容模式的大小限制。
