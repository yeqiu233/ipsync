# IP Sync V1.10.56

Joplin PC 菜单依据官方桌面版 3.7.1 的 Windows/Linux 菜单组织重新排列，增加对应命令、选项窗口、标签栏、导航历史、命令面板、快捷键和带确认的笔记/笔记本拖拽移动及内嵌基础富文本编辑（复杂 Markdown 继续使用源码）。仍为网页版适配，不宣称完整官方功能等价；不修改同步引擎。

Joplin 桌面工作台重构：客户端式菜单栏与图标工具栏、独立三栏滚动、可折叠目录树、拖动记忆栏宽、右键菜单、内嵌 CodeMirror 专业编辑器、快速切换编辑布局、笔记导航标签。仅修改前端与版本信息，不改变官方同步引擎或数据目录；已安装 V1.10.54 的 Joplin 组件无需重建。

Joplin：新增正文待办勾选、查找替换、字数统计、字号及专注编辑、最近访问、笔记模板、高级搜索、缓存统计、附件上传进度及单段 HTTP Range。无 AI 依赖。在线更新后执行 `sudo bash /opt/wgsync/app/joplin/install.sh` 更新独立组件。

Joplin 增强：专业 Markdown 编辑器、受限无损富文本、简单表格编辑、目录、打印/PDF、快捷键、置顶、全局标签管理、空笔记本回收与恢复、属性、冲突对比合并、同步进度、定时 JEX 备份、已有 WebDAV 连接组复用、流式附件传输（默认 5 MiB，可设至 100 MiB）。先在线更新，再执行 `sudo bash /opt/wgsync/app/joplin/install.sh` 更新独立组件，不重构 IP Sync 镜像。实际 Joplin 容器及 WebDAV 兼容性仍需验证。

Joplin 大幅完善：回收站笔记恢复、复制和批量移动/删除/恢复、笔记本重命名和移动、标签筛选、排序、收藏（IP Sync 独立状态）、冲突笔记查看、网页历史 20 版、JEX 备份及下载、Markdown 导入导出、正文内嵌图片和可点击的音视频/PDF/笔记链接、待办到期时间、拖拽附件、附件上限 5/10/20 MiB、连接检测和同步记录。端到端加密可通过宿主机官方 CLI 交互解密；仍需验证同步兼容性。升级后执行 `sudo bash /opt/wgsync/app/joplin/install.sh` 更新独立组件。详见 app/joplin/README.md。

Joplin：增加可选服务端自动同步（默认关闭，首次手动验证后开启）、Markdown 工具栏、标签、待办状态、移动笔记、附件及图片预览（单文件 5 MiB）。升级后需要执行 `sudo bash /opt/wgsync/app/joplin/install.sh` 更新独立组件，不重构原 IP Sync 镜像。

Joplin 预览版增加 Markdown 安全实时预览（源码/分栏/阅读）、自动保存到独立 Joplin 缓存、切换目标保护及组件安装健康检查。远端同步仍为手动确认。

新增可选 Joplin 笔记管理预览版。先在线升级，再在宿主机执行 `sudo bash /opt/wgsync/app/joplin/install.sh` 安装独立组件；原 Python 镜像和 compose.yaml 不变。首次同步请先导出 JEX 备份，并在测试同步目录验证。本版支持 WebDAV/Joplin Server 独立配置、手动同步、笔记本与笔记读取搜索、Markdown 新建编辑（首次核对后开启），不支持自动切换、删除、附件上传、加密配置及富文本编辑；参见 `app/joplin/README.md`。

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
