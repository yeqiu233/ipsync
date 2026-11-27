# IP Sync V1.9.16 — 极简沉浸式编辑工作区

基于 V1.9.15 完整源码。统一 ONLYOFFICE、Monaco、CodeMirror、Markdown、PDF.js 及图片独立预览工作区的顶部布局。

- 默认 44px 单行工具栏，文件名过长自动省略；取消常驻的工作区副标题和诊断行。窄屏自动收纳次要操作。
- 点击状态圆点或文字查看详细状态、原文件读取、回调签名、回调次数和保存说明；保留手动查询入口。
- Office 页面每 4 秒自动查询回调，区分加载、就绪、等待写回、上次已保存、异常等状态；隐藏页面暂停查询，恢复可见时刷新。仅显示已核验的最近一次写回，不把 Office 内部保存等同于实际存储保存。
- 沉浸模式隐藏 IP Sync 顶栏及 Markdown 附加工具栏（文档内容区域占满浏览器视口，不是系统级全屏）。右上角悬浮退出按钮，或在外层页面按 Esc 退出。编辑器内 iframe 可能拦截 Esc，此时使用悬浮按钮。浏览器按编辑器类型记忆模式。
- 文本/代码继续主动保存，未保存关闭提醒、草稿下载、格式化、对比、Markdown 双栏预览均保留。Office 关闭时保留回调授权，避免最终回传被阻断。
- 不调整 ONLYOFFICE、NPM、Docker、编辑器安装方式或现有存储接口。无需新增配置或重建镜像。

## 升级 V1.9.15 → V1.9.16

先保存并关闭正在编辑的文件，将增量包上传至 /opt：

```bash
cd /opt/webdav-github-sync
(
  set -e
  unzip -t /opt/ip-sync-v1.9.16-update.zip
  docker compose stop
  unzip -o /opt/ip-sync-v1.9.16-update.zip -d .
  docker compose start
)
```

升级后 Ctrl+F5，重新打开文件。增量包不包含 .env、config.yaml、compose.yaml、data/，不删除原有文件或缓存。

## 验证与限制

- Python 全量 pytest：436 项及 125 项子测试通过。
- Chromium：模拟 DocsAPI 与状态接口，验证 44px 工具栏、诊断弹窗、自动查询、回调状态、沉浸模式、模拟浏览器偏好存储、360px 窄屏、错误提示和关闭确认。
- Chromium：使用实际本地 HTTP 后端（模拟存储）及 CodeMirror 备用模式验证 Markdown 预览、滚动、模式、分隔线、安全及手动保存。
- Node 语法检查通过。未连接实际 ONLYOFFICE、Monaco、PDF.js 或生产服务器验证；浏览器偏好存储在模拟环境中测试。Markdown 非沉浸模式仍保留专用工具栏。未实现操作系统级全屏或服务端自动强制保存 Office 文档。

---

# IP Sync V1.9.15 — Markdown 双栏实时预览

基于 V1.9.14 完整源码。原版预览在 Monaco AMD loader 启用后加载 UMD 格式的 Markdown-it / DOMPurify，可能无法取得所需全局对象；资源未安装或加载失败也会退回纯文本。新版不再依赖这两个前端下载资源：随 app 内置 markdown-it-py 4.2.0 和 mdurl 0.1.2（保留原始许可证），通过本机已授权编辑会话调用只读渲染接口，无需 npm、pip、外部 CDN 或镜像重建。Monaco 与 CodeMirror 均继续作为源文档编辑器。

- 打开 MD 默认左右对照：左侧源码，右侧实时排版预览；支持源码、双栏、仅预览三种模式。
- 标题、列表、引用、表格、粗斜体、删除线、代码块、任务列表、分割线、HTTP(S) 链接等。
- 按源文档行号近似同步滚动，支持开关；分栏宽度可拖动或按左右键调整。
- MD 默认自动换行，Monaco 缩略图关闭；增加常用 Markdown 插入工具栏。
- 防抖渲染，不覆盖较新的编辑内容；渲染失败可重试。预览不写入存储，原来的主动保存、冲突检查、编码保留逻辑不变。
- HTML 原样转义，不执行脚本；远程图片显示占位，不自动请求外部资源。相对链接暂不跳转。左栏为源码，不是所示参考图的完整富文本所见即所得模式。
- 旧的 Markdown-it / DOMPurify 下载缓存不删除；停止为 Markdown 预览自动下载安装这两项，其他编辑器的自动安装机制保留。ONLYOFFICE 配置与调用逻辑未修改。

## 升级 V1.9.14 → V1.9.15

先保存并关闭正在编辑的文件，将增量包上传到 /opt：

```bash
cd /opt/webdav-github-sync
(
  set -e
  unzip -t /opt/ip-sync-v1.9.15-update.zip
  docker compose stop
  unzip -o /opt/ip-sync-v1.9.15-update.zip -d .
  docker compose start
)
```

浏览器 Ctrl+F5，重新打开 MD 文档。无需配置 Markdown 服务，无需修改 NPM 反代，也无需安装新容器或重建镜像。增量包不包含 .env、config.yaml、compose.yaml、data/。

## 验证与限制

- Python 全量 pytest：436 项及 125 项子测试通过；包括新增 Markdown 渲染、授权限制、恶意 HTML / 链接安全测试。
- Chromium：本地真实 HTTP 后端 + 模拟存储 + 注入页面和 API 转接（沙箱禁止浏览器直接访问本地地址）；验证 CodeMirror 备用模式下默认分栏、表格、代码块、实时预览、双向滚动、模式切换、调整宽度、安全过滤和主动保存。
- Node 检查 external-editor.js 和 ui.js 语法通过。
- 未取得实际 Monaco 资源，未完成真实 Monaco 浏览器联调；生产 Docker、WebDAV/GitHub、ONLYOFFICE 未实际部署验证。未核实用户服务器的具体预览故障是资源缺失还是 AMD 加载冲突。

---

# IP Sync V1.9.14 — ONLYOFFICE 打开诊断

基于 V1.9.13 完整包。原版 onError 忽略事件中的错误码和描述，onAppReady 也被误当作文档内容就绪。新版区分 API 加载、编辑器加载、文档内容就绪，并显示 ONLYOFFICE 原始错误码与描述（隐藏描述中的 URL）。打开 Office 工作区后每 4 秒查询本会话的文件接口和回调状态，错误不会被状态刷新覆盖。显示原文件读取成功/失败、回调签名/状态及保存结果；仅统计有效会话中进入相应处理器的请求。不会访问或输出 JWT 密钥、文件授权链接。打开及保存的安全校验保持不变，不修改反向代理或 ONLYOFFICE 服务器配置。

## 升级（V1.9.13 → V1.9.14）

请先保存并关闭所有编辑工作区。将增量包上传至 `/opt` 后执行：

```bash
cd /opt/webdav-github-sync
(
  set -e
  unzip -t /opt/ip-sync-v1.9.14-update.zip
  docker compose stop
  unzip -o /opt/ip-sync-v1.9.14-update.zip -d .
  docker compose start
)
```

浏览器 Ctrl+F5 后重新打开测试表格。增量包不包含 `.env`、`config.yaml`、`compose.yaml`、`data/`，无需重构镜像。既有编辑会话在容器重启时失效，应重新打开文件。

## 验证及限制

- 相关 pytest 42 项通过；新增真实本地 HTTP 请求配合模拟存储，覆盖文件读取成功、存储冲突、回调签名通过和失败。
- Node 模拟 ONLYOFFICE 事件及状态刷新通过；JS 语法检查通过。
- 未与生产 ONLYOFFICE 进行联调；本版修复的是错误信息丢失和状态判断不准确，并不宣称已解决用户实际打开失败的根因。
- `healthcheck` 通过只表示 IP Sync 能访问 Office，不能证明 Office 能反向获取文档、JWT 一致或回调可达。

---

# IP Sync V1.9.13 — ONLYOFFICE 连接测试修复

基于 V1.9.12。旧版测试按钮只读取已保存的接口地址，忽略当前表单；没有检测中状态，网络错误也缺少具体提示。新版直接检测当前输入的文档服务根地址，点击立即显示进度，防止重复点击，并在按钮下显示检测结果、HTTP 状态（异常时）、用时和检测地址。浏览器等待上限 20 秒。区分证书错误、连接/读取超时、网络连接错误、HTTP 异常、非 true 响应。保留 TLS 证书校验，不跟随重定向。

测试只访问 `/healthcheck`，不自动保存接口、不发送 JWT、不撤销已有编辑会话。检测成功后，如有配置变动，请点击原有“保存 Office 接口”按钮。健康检查通过不代表 JWT 和 IP Sync 回调已验证，仍需实际打开并保存一份测试文档。未连接用户的生产服务器。

## 升级（V1.9.12 → V1.9.13）

保存并关闭编辑工作区，将增量包上传至 `/opt`，执行：

```bash
cd /opt/webdav-github-sync
(
  set -e
  unzip -t /opt/ip-sync-v1.9.13-update.zip
  docker compose stop
  unzip -o /opt/ip-sync-v1.9.13-update.zip -d .
  docker compose start
)
```

浏览器 Ctrl+F5 强制刷新。增量包不包含 .env、config.yaml、compose.yaml、data/，无需重构镜像。完整包仅包含 V1.9.13 一个项目目录。未修改原有编辑器安装策略或 Docker 架构。

## 验证

- V1.9.13、V1.9.12、V1.9.2 相关 pytest 测试 41 项通过（包含测试用 HTTP 接口）。
- Chromium 模拟健康检查响应：当前地址、加载状态、成功/失败显示、无配置写入通过。
- JS 语法检查通过。全量测试尝试运行，但在环境时间限制内未完成，不能宣称全量回归通过。
- 未进行生产 ONLYOFFICE、JWT 或回调联调。

---

# IP Sync V1.9.12 — 本地编辑器自动部署

基于 V1.9.11 完整源码。仍使用原来的 Docker 单容器和挂载方式；增量包不包含 `.env`、`config.yaml`、`compose.yaml`、`data/`，不需要重建镜像，也不安装 ONLYOFFICE 容器。

## 编辑器

- TXT / LOG / CSV：默认独立的 CodeMirror 5.58.3 文本工作区（复用随包已有离线组件）。
- JSON / YAML / YML / MD / JS / PY / SQL / Shell / Dockerfile / ENV 等：默认独立代码工作区。Monaco 0.52.2 就绪时优先使用；未就绪或加载失败时自动使用随包 CodeMirror 代码模式。支持主动保存、草稿下载、换行保留、UTF-8 / BOM / GB18030、修改前后对比；JSON 格式化保留数值原始字面值，JSON/YAML 保存前语法检查。YAML 格式化由本地 Prettier 组件提供，不保证业务配置可运行。Markdown 预览使用 Markdown-it 与 DOMPurify，禁止外部链接、图片和原始 HTML；组件未就绪时显示纯文本。
- Office：已有 ONLYOFFICE 接口配置自动继承；不安装 Office，不需要设置本地组件。DOCX/XLSX/PPTX 已配置外部服务时默认使用 ONLYOFFICE；未配置时使用基础只读摘要（文字提取、表格前 100 行/40 列，不保留完整排版），可下载原文件。旧 XLS/XLSM 可只读预览，其他旧格式下载原文件。首次接入外部 Office 仍必须提供真实服务地址及匹配 JWT，回调地址默认当前访问地址，实际须能被外部文档服务访问。健康检查只检验 /healthcheck，不等于真实回调验证。
- PDF：本地 PDF.js 阅读（翻页、跳页、缩放、旋转、下载），暂不含全文搜索/目录/缩略图。未就绪时可下载原文件。图片使用浏览器原生查看器（缩放、旋转、原始尺寸）；音视频沿用现有原生播放器。PDF/图片预览上限 32 MiB，Office 编辑上限 10 MiB，文本/代码编辑上限 1 MiB，远程连接本身的限制可能更低。
- 统一沿用 GitHub/WebDAV 写入和版本冲突检查。文件内容仍需主动保存，不因离开输入框提交；系统配置和刷新页面逻辑保留 V1.9.11。旧任务关联文件编辑入口保留。

## 自动资源安装

容器启动后自动并行安装缺少的固定版本资源，下载官方 npm 元数据及压缩包，SHA-512 校验后安全解压到 `data/monaco/vs`、`data/editors/`；不覆盖其他数据。失败后自动重试（约 5 分钟轮询、失败冷却 5 分钟），不会阻塞 DNS/IP 同步。已有资源直接复用；浏览器不连接 CDN，无需 Node.js。系统设置 → 编辑器管理可查看状态及立即重试。首次自动安装需要服务器能访问 `https://registry.npmjs.org` 并具有数据目录写权限。发布 ZIP 未包含无法在本次环境下载的 npm 包，故完全无外网环境下仅随包 CodeMirror 与原生预览立即可用。

## 升级（V1.9.11 → V1.9.12）

先保存并关闭现有编辑工作区。将增量包上传至 `/opt` 后：

```bash
cd /opt/webdav-github-sync
(
  set -e
  unzip -t /opt/ip-sync-v1.9.12-update.zip
  docker compose stop
  umask 077
  tar -czf /opt/ip-sync-v1.9.11-backup-$(date +%Y%m%d-%H%M%S).tar.gz app config.yaml .env compose.yaml data
  unzip -o /opt/ip-sync-v1.9.12-update.zip -d .
  docker compose start
  docker compose logs --tail=100
)
```

浏览器 Ctrl+F5。容器重启会清除内存中的编辑授权及登录会话。资源自动准备，不需手工执行 npm 或额外 Docker 命令。已有 Office 配置无需重复填写；没有配置时保持关闭。

## 测试与限制

- Python 全量回归（415 项通过，125 子测试通过）；后续新增 YAML 格式化加载入口及 PDF 跳页后，相关 Python 测试 29 项通过，浏览器代码/文本回归通过。
- Chromium 使用真实本地 HTTP API 桥接和模拟远程存储，验证 CodeMirror 离线代码/文本编辑、JSON 大整数保持、YAML 语法检查、CRLF 保存、自定义确认；V1.9.11 配置失焦保存和页面恢复回归通过。
- 本次执行环境无法解析 npm registry 域名，无法实际下载 Monaco/PDF.js/Markdown-it/DOMPurify/Prettier 或真实启动 Docker/外部 ONLYOFFICE 联调。安装校验、失败重试等通过模拟包测试；外部资源真实加载需要在目标环境确认。此版本使用现有 CodeMirror 5，并未升级到 CodeMirror 6；YAML 校验由后端 PyYAML 提供，未集成 monaco-yaml 语言服务器；图片为原生查看器，并未集成 Viewer.js。
- 发布完整包及 V1.9.11 → V1.9.12 增量包；不再发布 V1.7.3 累计升级包。


---

# IP Sync V1.9.11 — 操作级自动保存与页面状态保留

基于 V1.9.10 完整安装包修改，保留原有功能、数据和 Docker 部署方式。

## 更新内容

- 输入文本、数字、密码等配置项时只更新页面草稿，不会逐字向服务器提交。点击其他位置、Tab 离开或在单行输入框按 Enter，即触发保存；下拉选项、开关、排序和已经确认的配置修改自动提交。不需要切换页面或关闭任务设置。
- 使用现有服务器端配置校验、修订号校验及原子写入机制。校验或网络失败保留草稿和原有已保存配置，提示失败并允许修正或点击状态重试。连续保存串行执行，成功保存不重新绘制表单，不中断下一项输入。新增任务、连接组等未完成的无效配置仍需补齐后才能保存。
- 高级 JSON、配置导入、文件编辑、DNS 记录写入等显式确认操作保留原有提交/确认边界；配置导入确认应用后自动保存。文件内容不会因为失去焦点而自动写入远端。
- 浏览器刷新、强制刷新、再次访问控制台、页面内刷新与重新加载不再主动跳转运行总览。优先恢复当前标签页所在模块，并以浏览器最近使用的模块作为新标签页的回退；记忆总览子标签及系统设置选中的连接组。成功退出或重新登录清除页面记忆，重新登录后默认运行总览。浏览器存储不可用时使用默认页面。
- 自动保存不关闭当前弹窗；浏览器整页重载恢复主模块，而不是重建临时弹窗、未保存的远端文件编辑内容或多窗口文件管理目录。直接刷新尚未完成输入或正在保存的页面时保留浏览器的离开保护提示。
- 版本号和静态资源缓存更新为 V1.9.11。仅提供完整安装包和 V1.9.10 → V1.9.11 增量升级包，不再提供 V1.7.3 累计包。

## 常规升级（V1.9.10 → V1.9.11）

将增量升级包上传到 `/opt`，执行：

```bash
cd /opt/webdav-github-sync
(
 set -e
 unzip -t /opt/ip-sync-v1.9.11-update.zip
 docker compose stop
 umask 077
 tar -czf /opt/ip-sync-v1.9.10-backup-$(date +%Y%m%d-%H%M%S).tar.gz app data config.yaml .env compose.yaml
 unzip -o /opt/ip-sync-v1.9.11-update.zip -d .
 docker compose start
 docker compose logs --tail=100
)
```

浏览器 Ctrl+F5。容器重启可能使原登录会话失效，重新登录后默认进入运行总览。无需重新构建镜像；增量包不覆盖 .env、config.yaml、compose.yaml、data/。

## 验证

- Chromium 自动化使用本地真实 HTTP API 桥接（运行环境限制浏览器直接导航）：验证输入期间不提交、失焦/Tab/Enter 提交、开关及凭据保存、慢响应时输入不丢失、非法配置不落盘及修正重试、任务设置内保存、各主模块恢复、总览子标签、浏览器存储回退和退出/登录清理。浏览器重载以重建页面并恢复浏览器存储模拟。
- V1.9.9 历史记录、预览、工作区及媒体链接回归通过（普通导航的断言已按新规则更新）；V1.9.10 六种屏幕宽度的说明居中回归通过。
- Python 相关测试 11 项通过；JavaScript 语法检查、Python 编译和安装包一致性检查通过。
- 未在生产服务器或实际 Docker 容器中部署验证。


---

# IP Sync V1.9.10 — 文件管理说明居中

基于 V1.9.9 完整安装包修改。

- 文件管理标题下方的「查看更多说明」相对于标题水平居中；标题与说明保持紧凑的上下布局。桌面及移动端均保持可见，工作区操作栏原有布局不变。
- 版本号及静态资源缓存版本更新为 V1.9.10。
- 不修改同步、DNS、文件管理业务逻辑、配置结构或 Docker 依赖。
- 从本版起仅提供完整安装包和上一版本增量升级包，不再发布 V1.7.3 累计升级包。

## 常规升级（V1.9.9 → V1.9.10）

将增量包上传至 /opt 后执行：

```bash
cd /opt/webdav-github-sync
(
 set -e
 unzip -t /opt/ip-sync-v1.9.10-update.zip
 docker compose stop
 umask 077
 tar -czf /opt/ip-sync-v1.9.9-backup-$(date +%Y%m%d-%H%M%S).tar.gz app data config.yaml .env compose.yaml
 unzip -o /opt/ip-sync-v1.9.10-update.zip -d .
 docker compose start
 docker compose logs --tail=100
)
```

浏览器 Ctrl+F5。无需重新构建镜像，增量包不覆盖 .env、config.yaml、compose.yaml 或 data/。

## 验证
Chromium 实测 1440、1024、681、680、390、320 px 六种视口宽度，标题及说明中心坐标偏差不超过 1 px、说明位于标题下方且没有页面横向溢出。V1.9.9 浏览器回归脚本通过；V1.9.8/1.9.9 相关 Python 测试 5 项通过，JavaScript 语法与 Python 编译检查通过。未连接生产服务器或实际 Docker 容器验证。


---

# IP Sync V1.9.9 — 独立结果弹窗、工作区导航与媒体播放

基于正式 V1.9.8 完整源码，原有配置、同步、DNS 推送、双栏文件管理功能不变。

## 更新内容
- 文件管理顶部将窗口标签、新窗口和排列窗口合并为统一的工作区操作栏，激活标签高亮，标签较多时内部横向滚动，移动端自适应。标题下保留说明入口。
- 普通任务、DNS 管理和运行总览中的历史记录、预览在当前页面上以独立弹窗打开，不再跳转到其他模块；保留分页、刷新、清空确认、DNS IP 明细及普通预览复制。任务卡片增加预览入口。弹窗沿用桌面拖动、缩放、最大化机制。
- 浏览器刷新时依据当前标签页 sessionStorage 与 Navigation Timing 的 reload 类型恢复原模块；普通新导航/重新打开默认运行总览，退出登录时清除记忆。只记忆模块，不保存打开的文件窗口、目录或弹窗。浏览器会话恢复/BFCache 的行为可能取决于浏览器。
- 视频和音频播放器提前缓冲；WebDAV 流式读取块由 256 KiB 缩小到 64 KiB，并返回 X-Accel-Buffering: no（支持的反代才生效），保留 Range 定位能力。浏览器原生硬件解码由浏览器、设备及编码决定，程序无法强制开启。无服务器转码、无额外依赖。未测量真实首帧耗时。GitHub 仍需完整读取并校验文件后返回范围数据，长视频建议放 WebDAV。
- 视频/音频窗口新增「外部播放器」入口：主动创建有效 2 小时的只读单文件播放地址，可复制到 VLC、PotPlayer 等支持 HTTP 网络串流的电脑或手机播放器，支持 HEAD 和 Range。无需暴露远端账号密码。播放器需能访问 IP Sync 服务；不自动唤起本机应用。地址为访问凭证，建议 HTTPS，不分享、不记录在公开日志；可主动撤销，当前登录会话退出或容器重启后失效。过期和撤销阻止新的请求，已经开始的流不强制断开。最多 128 个有效地址，不写入磁盘。

## 常规升级（V1.9.8 → V1.9.9）

```bash
cd /opt/webdav-github-sync
(
 set -e
 unzip -t /opt/ip-sync-v1.9.9-update.zip
 docker compose stop
 umask 077
 tar -czf /opt/ip-sync-v1.9.8-backup-$(date +%Y%m%d-%H%M%S).tar.gz app data config.yaml .env compose.yaml
 unzip -o /opt/ip-sync-v1.9.9-update.zip -d .
 docker compose start
 docker compose logs --tail=100
)
```

浏览器 Ctrl+F5。无需重建镜像或新增 Python 依赖。不覆盖 .env、config.yaml、compose.yaml 或 data/。

## 验证与限制
410 项自动化测试及 124 项子测试通过（新增限时地址鉴权、单路径权限、HEAD、Range、撤销、过期测试）；JavaScript 语法检查通过。Chromium 模拟接口验证了任务/DNS/运行总览结果弹窗、模拟 reload 和普通打开的页面恢复逻辑、文件工作区及限时播放地址创建与撤销；V1.9.7 文件管理浏览器回归测试通过。构建环境禁止浏览器真实网络导航，刷新类型与 sessionStorage 使用模拟注入测试，尚未真实浏览器重新加载联调。未测试真实 WebDAV/GitHub、外部播放器、硬件加速、首帧性能、Docker 和跨版本完整数据迁移。

---

# IP Sync V1.9.8 — 页面说明与在线音视频预览

基于 V1.9.7 实际完整源码，保留原有业务逻辑、存储连接及所有已有功能。

## 更新内容
- 运行总览、任务管理、DNS 管理、文件管理、系统设置、运行日志统一增加标题说明旁的「查看更多说明」链接。原任务/DNS 工具栏问号按钮移除；说明以项目统一弹窗展示。移动端优先保留紧凑的说明入口。
- 文件管理点击音视频文件名称即打开在线播放器，也可通过「打开方式 → 在线播放」进入。支持浏览器原生播放/暂停、进度、音量和视频全屏，关闭弹窗停止播放；可下载原文件。
- 支持尝试预览 MP4/M4V/WebM/OGV/MOV/MKV/AVI/MPEG/MPG/TS/FLV/WMV 与 MP3/M4A/AAC/WAV/OGG/OPUS/FLAC/WMA/AIFF 等扩展名。真正能否播放取决于浏览器、设备及编码格式；本版不安装 FFmpeg、不转码，不提供 HLS 专用播放器或 DRM 支持。
- WebDAV 通过已保存连接以流式响应转发媒体字节，支持后端服务实际提供的 HTTP Range（206/416）。如果 WebDAV 忽略范围请求，正常回传完整流，不保证快进定位。GitHub 沿用现有 Contents/Blob 完整性校验后按字节范围返回；每次请求可能重新缓冲完整文件，建议只在 GitHub 中预览小型媒体，长视频建议使用 WebDAV。GitHub 上游大小限制、代理、超时和网络速度仍适用。
- 媒体接口需要有效网页登录，读取权限沿用已保存的连接；不向浏览器暴露远端账号密码或 Token，不修改原始媒体，不添加额外 Python 依赖。仅允许已知音视频扩展名及安全相对路径，拒绝任意 URL 参数，不执行 HTML 等其他文件。

## 常规升级（V1.9.7 → V1.9.8）

```bash
cd /opt/webdav-github-sync
(
 set -e
 unzip -t /opt/ip-sync-v1.9.8-update.zip
 docker compose stop
 umask 077
 tar -czf /opt/ip-sync-v1.9.7-backup-$(date +%Y%m%d-%H%M%S).tar.gz app data config.yaml .env compose.yaml
 unzip -o /opt/ip-sync-v1.9.8-update.zip -d .
 docker compose start
 docker compose logs --tail=100
)
```

浏览器 Ctrl+F5。原有镜像和容器可继续使用，不覆盖 .env、config.yaml、compose.yaml、data/。

## 验证与限制
408 项自动化测试、124 项子测试通过；其中新增 3 项覆盖媒体类型/路径与 Range 解析、WebDAV 实际本地 HTTP 模拟服务流式范围响应、GitHub 模拟范围响应。Chromium 通过本地渲染测试验证六个页面说明窗口、WebM 和 WAV 原生解码/播放及移动端布局。由于构建浏览器不允许直接 HTTP 导航，浏览器测试将实际媒体端点返回的数据作为 Blob 播放，HTTP Range 由独立 Python HTTP 测试验证；并非真实浏览器到远端服务的端到端验证。未真实联调 Docker、WebDAV、GitHub、长视频、反向代理或手机设备。


# IP Sync V1.9.7 — 紧凑工作区与文件传输限制调整

基于正式 V1.9.6 源码，不改变自动同步、DNS 推送及配置数据结构。

## 本版修改
- 双栏复制/移动弹窗去掉重复的“目标目录”和输入行；两侧各保留一组导航与面包屑。右侧铅笔按钮仍可手动输入路径。
- 文件管理不再设置固定的最小工作区高度，根据实际视口及标题栏高度自动填充余下宽度和高度；文件列表内部滚动，状态栏始终在窗口内。移动端扣除底部导航高度。
- 移除主内容区域底部版本/配置加载角标；保留右上角保存状态和侧栏版本标识。主页面标题、说明和操作按钮尽量同排；任务及 DNS 大段说明折叠进 ? 按钮。
- 任务卡片更新渐变标题区、开关、拖拽手柄、信息及统计排版；普通任务显示源连接组，避免同步类型重复。保留设置弹窗、自动保存及所有操作。
- 独立文件管理取消旧有单文件 10 MiB、GitHub 连接的 1 MB 传输上限、目录合计 64 MiB、300 项及 32 层限制、上传批次 50 文件/250 目录限制，以及文件管理 API 15 MiB JSON 请求限制。GitHub 大文件使用 Contents 元数据与不可变 Git Blob 读取，并校验 SHA 与长度。编辑器、普通自动同步仍保留原来的大小保护。
- **真实边界**：GitHub Contents/Blob API 支持范围最大约 100 MB/文件（超出需使用 Git LFS 等其他机制，本版未集成）；GitHub 单目录 API 不完整时拒绝递归操作。WebDAV 目录 XML 安全保护、网络超时、反代请求大小及远端配额仍适用。当前传输仍采用内存缓冲（上传为 Base64 JSON，目录复制及 ZIP 亦非流式），不是无限文件大小保证；超大文件或目录可能耗尽浏览器或容器内存，请按可用内存操作。不绕过服务端锁或同名覆盖保护。

## 常规升级（V1.9.6 → V1.9.7）

将升级包放在 /opt 后执行，实际路径不同请自行替换：

```bash
cd /opt/webdav-github-sync
(
 set -e
 unzip -t /opt/ip-sync-v1.9.7-update.zip
 docker compose stop
 umask 077
 tar -czf /opt/ip-sync-v1.9.6-backup-$(date +%Y%m%d-%H%M%S).tar.gz app data config.yaml .env compose.yaml
 unzip -o /opt/ip-sync-v1.9.7-update.zip -d .
 docker compose start
 docker compose logs --tail=100
)
```

浏览器 Ctrl+F5。无需重新构建镜像或下载依赖。升级包不覆盖 .env、config.yaml、compose.yaml、data/。

## 验证
405 项 Python 自动化测试、124 项子测试通过；新增 5 项覆盖配置上限隔离、12 MiB WebDAV 读取、GitHub 大 Blob 与损坏校验、超过 64 MiB / 300 项目录复制与 ZIP、超过 15 MiB 请求的 12 MiB 上传及下载。Chromium 模拟存储测试通过，包含 1600×768 及 390×844 工作区宽高适配、双栏复制/拖拽移动、目录下载/上传，卡片/保存失败与重试/弹窗回归测试通过。未真实联调 GitHub、WebDAV、Docker、大文件内存压力、反向代理及跨版本完整数据迁移。
# IP Sync V1.9.6 — 双栏文件传输与目录管理

基于正式 V1.9.5 完整源码。文件管理窗口默认最大化，保留还原、拖动、排列功能。普通任务和 DNS 卡片统一标题、信息区、统计区和操作区；不改同步和 DNS 推送逻辑。

## 文件管理

- 文件夹可下载（ZIP）、重命名、递归复制和移动。支持 WebDAV/GitHub 及不同已保存连接。当前一次选择一个文件或目录，未开放直接递归删除目录。目录最大 300 项（含根目录和子目录）、64 MiB、32 层；单文件仍受各连接原有限制（WebDAV 最大 10 MiB，GitHub 取配置上限）。
- 同一 WebDAV 账号和根地址内的目录重命名/移动使用原生 MOVE，禁止覆盖，执行后检查目录内容。跨空间复制按目录结构逐个写入，校验完整文件和目录清单；移动先完成复制，再清理源。跨 WebDAV 源目录清理需服务端确认 Depth: infinity 独占锁，否则保留源目录并提示手动处理。GitHub 使用文件 SHA 逐项删除，不保证事务性；目标空目录使用 .gitkeep 占位文件。出现异常时请检查两端实际状态，目标可能存在已复制的部分文件，不自动回滚或覆盖。
- 复制/移动弹窗左右两栏均可浏览目录。选中左栏项目可按按钮复制/移动；也可左右双向拖拽，支持拖到目标文件夹，拖拽默认移动且须二次确认，完成后刷新两栏，可连续拖拽。关闭弹窗后刷新原文件窗口。手机端上下排列，可用按钮操作。
- 上传打开拖放弹窗，可选择文件或文件夹，保留相对目录；支持 Chromium 等浏览器的目录拖放 API。单批最多 50 文件、250 目录、64 MiB；同名文件拒绝覆盖，允许已有目录接收新文件。浏览器文件夹选择不保证返回空文件夹，拖放目录时可以保留空文件夹。GitHub 以 .gitkeep 表示空目录。上传失败报告部分结果。
- 原内置/外部编辑器、多窗口、自动保存、任务配置和历史记录保留。

## 常规升级（V1.9.5 → V1.9.6）

将升级包放在 /opt 后执行（如实际部署路径不同，请修改路径）：

```bash
cd /opt/webdav-github-sync
(
 set -e
 unzip -t /opt/ip-sync-v1.9.6-update.zip
 docker compose stop
 umask 077
 tar -czf /opt/ip-sync-v1.9.5-backup-$(date +%Y%m%d-%H%M%S).tar.gz app data config.yaml .env compose.yaml
 unzip -o /opt/ip-sync-v1.9.6-update.zip -d .
 docker compose start
 docker compose logs --tail=100
)
```

浏览器 Ctrl+F5。Dockerfile、compose.yaml、requirements.txt 与 V1.9.5 及 V1.7.3 字节一致。无需重新构建镜像或下载依赖。升级包不覆盖 .env、config.yaml、compose.yaml、data/。

## 验证与限制

400 项 Python 测试、124 项子测试通过；13 项新增测试包含目录快照、ZIP、复制、移动、同名冲突、锁确认、失败保护及 GitHub 空目录。修正旧测试对随机 UUID 中偶然包含 abc 的误判（改查精确 token 值和字段，不改业务逻辑）。通过模拟远程存储的 Chromium 浏览器测试，包括默认最大化、ZIP 下载、双栏目录复制、反向拖拽移动、两栏刷新、文件夹选择上传；通过原卡片、自动保存、弹窗拖拽和移动端布局测试。尚未真实 WebDAV/GitHub、Docker、第三方编辑器及手机实机联调，未验证真实目录拖放及跨版本完整运行状态迁移。对有大量文件的文件夹，请拆分操作。

---

# IP Sync V1.9.5 — 卡片任务与自动保存

基于正式 V1.9.4 完整源码，未修改同步、DNS 推送、文件传输、编辑器后端业务逻辑。

- 普通任务及 DNS 任务改为响应式卡片。显示运行状态、最近完成/下次执行、关键配置、IP 统计。保留排序、启用/停用、删除、复制，支持立即执行和历史入口。普通任务也新增复制操作。未启用的任务不能直接执行。
- 点击设置打开独立弹窗，原有表单、列组合、监控策略、DNS 执行策略继续使用。完成、关闭或 Esc 时自动保存；失败留在弹窗中并保留修改。
- 项目自身的 HTML dialog 统一添加可拖动的顶部条、右下角缩放手柄、最大化/还原按钮。支持常用标题栏拖动和嵌套原生弹窗；保留确认和取消机制。移动端使用自适应弹窗，不启用自由拖动或缩放。第三方 ONLYOFFICE 自身内部窗口不受控制。
- 切换功能页、关闭任务设置、退出登录时自动保存并应用；顶部显示橙色待保存/保存中、绿色已保存、红色保存失败（点击重试）。无修改不重复写入；保存失败阻止导航，保留输入及原服务器版本冲突校验。点击状态按钮可立即保存。浏览器刷新/直接关闭时仍有未保存提醒。高级 JSON 编辑仍须点击应用到表单；文件编辑和 DNS 写入等业务操作依然需明确提交，不会自动执行。其他具有独立确定/取消按钮的配置弹窗先确认后才进入全局配置。

## 常规升级（V1.9.4 → V1.9.5）

```bash
cd /opt/webdav-github-sync
(
  set -e
  unzip -t /opt/ip-sync-v1.9.5-update.zip
  docker compose stop
  umask 077
  tar -czf /opt/ip-sync-v1.9.4-backup-$(date +%Y%m%d-%H%M%S).tar.gz app data config.yaml .env compose.yaml
  unzip -o /opt/ip-sync-v1.9.5-update.zip -d .
  docker compose start
  docker compose logs --tail=100
)
```

浏览器 Ctrl+F5。不要覆盖 .env、config.yaml、compose.yaml 或 data/。无需重建镜像或下载 Python 依赖。

## 验证范围

- `PYTHONPATH=app pytest -q tests`：387 项通过、124 项子测试通过。
- Chromium 真实本地 HTTP 配置接口测试：卡片、弹窗拖动/缩放、最大化/还原、切换表单类型、保存失败及重试、切换页面自动保存、移动布局。
- V1.9.4 文件管理浏览器回归脚本：多窗口、目标路径、模拟跨存储复制、手机端布局通过。
- JavaScript 语法检查及 ZIP 完整性检查；V1.9.4 和 V1.7.3 的 Dockerfile、compose.yaml、requirements.txt 与新版逐字节一致。
- 未测试所有历史弹窗逐个交互、真实手机触摸、真实 Docker 或远程服务；未重新执行 V1.7.3 完整状态迁移测试。Monaco 仍按 V1.9.4 的一键安装方式，未预装真实资源。

---

# IP Sync V1.9.4 — 紧凑工作区与编辑器管理

基于正式 V1.9.3 完整源码。保留任务、DNS、IP 分组、汇总统计和多窗口文件管理功能。

## 本次更新

- 文件管理标题、窗口标签、新窗口、排列窗口同一行；页面主体取消最大宽度限制，缩减主导航顶部栏及内容边距。手机端自动换行。
- 文件窗口及跨存储目标目录使用统一的后退、前进、根目录（房屋图标）、刷新图标。目标目录标题旁显示可点击的面包屑路径，保留手动输入及回车确认。目录历史仅在成功读取后推进；更换存储、仓库或分支时清空目标目录历史。
- 编辑器配置保留内置编辑器、Monaco 和可选 ONLYOFFICE。移除 Windows 编辑助手入口、下载与授权回传接口，忽略旧配置中的 local_enabled；不影响其他认证信息。
- Monaco 新增一键安装：服务端从官方 npm 仓库下载固定 0.52.2 版本，核验官方元数据 SHA-512 完整性，检查归档路径及解压大小，先暂存再安装到 `data/monaco/vs`。成功后资源全部由项目自身提供，不依赖 CDN，不需要安装电脑软件。原有资源可继续使用。

**注意：当前制作环境无法连接 npm 仓库，真实 Monaco 静态资源未随 ZIP 打包。** 升级后打开系统设置或文件管理的编辑器配置，点击「一键安装 Monaco」。首次需要服务器访问 `https://registry.npmjs.org`，且容器对 `data` 目录有写权限；失败可以重试，内置 CodeMirror 始终可用。ONLYOFFICE 仍需另行配置在线文档服务器。

## 常规升级（V1.9.3 → V1.9.4）

在实际部署目录执行（将 ZIP 放到 /opt）：

```bash
cd /opt/webdav-github-sync
(
  set -e
  unzip -t /opt/ip-sync-v1.9.4-update.zip
  docker compose stop
  cp -a app "app.v1.9.3.bak-$(date +%Y%m%d-%H%M%S)"
  unzip -o /opt/ip-sync-v1.9.4-update.zip -d .
  # 删除已经取消的本地编辑助手静态文件（即使未删除，其下载接口也已关闭）
  rm -f app/static/editor-helper.ps1
  docker compose start
  docker compose logs --tail=100
)
```

浏览器 Ctrl+F5。无需重建镜像；不覆盖 `.env`、`config.yaml`、`compose.yaml`、`data/`。如已配置 ONLYOFFICE，其配置保留。已有 Monaco 资源也保留。

## 验证及限制

- Python：387 项测试、124 项子测试通过（包括新增4项安装器测试；旧本地助手测试替换为禁用接口及在线编辑授权测试）。
- Chromium：多窗口拖动/缩放/排列、主窗口返回根目录/后退、跨存储目标目录前进/后退/刷新/根目录、模拟复制、移动端布局，以及编辑器安装失败重试和成功状态模拟通过。
- JavaScript 语法及归档完整性检查通过。
- 未获得真实 Monaco npm 包，未运行实际 Monaco 浏览器编辑；未进行真实 Docker、WebDAV、GitHub、ONLYOFFICE 联调或完整 V1.7.3 数据迁移。安装操作是在线获取资源而非离线预装；本体升级支持离线。

---

# 历史版本说明（仅供查阅，若与 V1.9.4 冲突以本版为准）

# IP Sync V1.9.3 — 桌面式多窗口文件管理

基于正式 V1.9.2 完整源码。原有存储、文件编辑器、DNS、任务及统计功能保留。本版不修改远程存储接口与配置数据格式。

## 使用方法

进入「文件管理」自动打开一个窗口。点击「＋ 新窗口」可打开更多独立窗口（最多8个）。每个窗口独立记录账号、仓库、分支、目录、搜索、排序、选中项和前进后退历史。

- 拖动标题栏移动窗口，拖动右下角调整尺寸；双击标题栏最大化或还原。窗口位置限制在当前网页文件管理工作区内。
- 点击窗口或顶部窗口标签切换焦点；标题栏按钮可最小化、最大化、关闭。操作进行中不允许关闭该窗口。
- 点击「排列窗口」：在工作区宽度至少1160像素且恰有两个窗口时左右平铺，否则级联排列。
- 移动端一次展示一个窗口，顶部标签切换；存储连接区域可折叠。切换应用内部导航时保留窗口，刷新网页后重新打开默认窗口。
- 跨存储复制/移动仍使用原有目标选择弹窗与版本校验机制。目标窗口需点击刷新以查看其他窗口的修改。此版未实现将文件直接拖到另一窗口完成传输；外部编辑器仍按原有打开方式使用。

## 升级（V1.9.2 → V1.9.3）

将 `ip-sync-v1.9.3-update.zip` 上传到 `/opt`，在部署目录执行：

```bash
cd /opt/webdav-github-sync
(
  set -e
  unzip -t /opt/ip-sync-v1.9.3-update.zip
  docker compose stop
  cp -a app "app.v1.9.2.bak-$(date +%Y%m%d-%H%M%S)"
  unzip -o /opt/ip-sync-v1.9.3-update.zip -d .
  docker compose start
  docker compose logs --tail=100
)
```

浏览器 Ctrl+F5。常规包及累计包均不覆盖 `.env`、`compose.yaml`、`config.yaml`、`data/`。已对照 V1.7.3 与 V1.9.2 的 Dockerfile、Compose、requirements 文件；本版不变更这些文件。

## 测试及边界

- pytest：383项测试及124项子测试通过。
- Chromium：多窗口独立状态、拖动、大小调整、最大化还原、最小化恢复、关闭、平铺、跨存储复制及移动端切换通过；旧文件管理及外部编辑器模拟回归通过。
- JavaScript 语法检查通过。浏览器测试使用真实应用前端、HTTP 测试桥与模拟存储；未连接真实 WebDAV、GitHub、ONLYOFFICE、Docker 或手机实机。
- 本次不重新执行完整 V1.7.3 运行数据迁移联调。第三方编辑器的资源及配置要求沿用 V1.9.2。

---

# IP Sync V1.9.2 — 可选外部编辑器与 Windows 本地编辑助手

基于正式 V1.9.1 完整源码修改。原有 CodeMirror、内置 Office 风格表格编辑器、文件管理和同步任务均保留。不自动启用第三方服务。

## 1. 使用入口

文件管理 → 选择文件 → 打开方式。内置编辑器继续使用原有逻辑。系统设置或文件管理工具栏 → 编辑器配置，可以单独配置外部编辑器。编辑器设置立即独立保存到 `data/editor-bridge.json`（0600，JWT 密钥未加密，不包含在普通配置导出中）；保留此文件作为备份。修改配置会撤销当前外部编辑授权。

## 2. ONLYOFFICE Docs

本包提供接入、编辑工作区、文件下载和签名回调保存接口，不包含 ONLYOFFICE 文档服务器镜像。先独立部署可信的 ONLYOFFICE Docs，并在其配置中启用 JWT（浏览器、inbox、outbox），密钥一致。不要将示例密钥用于实际服务。镜像版本、许可证及资源需求请以实际部署版本的官方说明为准。

- 编辑器配置填写文档服务器根地址，如 `https://office.example.com`。
- 填写文档服务器能够访问的 IP Sync 根地址，如 `https://sync.example.com`。反向代理需允许 `/api/editor-office/file/` 和 `/api/editor-office/callback/` 路由请求（这两个接口使用限时授权，而不是 IP Sync 登录 Cookie）。不要将访问日志中的授权 URL 对外分享；建议脱敏。
- JWT 密钥填写文档服务器的相同密钥，至少 16 字符。回调下载地址必须与配置的文档服务器同源；不跟随重定向。默认 Authorization: Bearer 签名，也可接受文档服务 JSON token 字段；签名载荷须包含对应 key、status、url（保存回调）。不同版本或代理配置可能需调整，尚未真实联调。
- 浏览器与 IP Sync 服务器都必须能访问文档服务器，文档服务器必须能访问 IP Sync。文档服务器地址仅配置你自己控制且可信的服务；其 JS 会在专用编辑页面执行。HTTPS 网页应使用 HTTPS 文档服务器。内网部署需遵循文档服务器的私网请求安全配置，不要为所有不可信请求关闭限制。
- 文件管理选择 DOCX、XLSX 或 PPTX → 打开方式 → ONLYOFFICE → 打开编辑工作区。在 Office 中保存，点击“检查保存状态”查看回传结果。关闭 Office 编辑页后等待最终回调，再回到文件管理刷新。回调 status 2 / 6 下载保存，返回 error 0 前校验目标版本和保存内容。保存失败时请先从 Office 下载草稿，不要直接关闭页面。旧版 XLS、XLSM 等使用原有编辑器或 Windows 本地助手，暂不经 ONLYOFFICE 转换写回。

官方文档：https://api.onlyoffice.com/docs/docs-api/get-started/how-it-works/opening-file/ 和 https://api.onlyoffice.com/docs/docs-api/usage-api/callback-handler/

## 3. Monaco Editor（可选离线静态资源）

本次构建环境无法访问 npm，ZIP 不包含 Monaco 第三方资源，已完成本地资源检测、加载、保存接口及专用编辑页。资源未安装时显示未启用，CodeMirror 正常使用。

在能联网的电脑上安装 Node.js/npm 后运行 `npm pack monaco-editor@0.52.2`。将生成的 `monaco-editor-0.52.2.tgz` 传到服务器 `/opt`，在部署目录执行：

```bash
cd /opt/webdav-github-sync
mkdir -p data/monaco
tar -xzf /opt/monaco-editor-0.52.2.tgz --strip-components=2 -C data/monaco package/min/vs
# 检查两个文件是否存在，并确保容器 UID 10001 可以读取
ls data/monaco/vs/loader.js data/monaco/vs/editor/editor.main.js
```

务必仅使用可信的官方 npm 包，同时保留其许可证（Monaco Editor MIT 许可证）。重新打开编辑器配置确认检测到资源即可，不需要重启容器。选择代码文件 → 打开方式 → Monaco。支持常见文本与代码扩展名，保存使用 Ctrl+S 或顶部保存按钮，保留 UTF-8 BOM / GB18030 等原编码（混合换行在实际编辑保存时可能被编辑器统一）。当前 1 MiB 上限。实际 Monaco 静态资源加载和 worker 尚未实测。

## 4. Windows 本地编辑助手

编辑器配置勾选“允许 Windows 本地编辑助手”。下载 `IP-Sync-Editor.ps1`，在 Windows 10/11 的 Windows PowerShell 5.1 或兼容环境运行：

```powershell
powershell.exe -NoProfile -STA -File .\IP-Sync-Editor.ps1
```

如 Windows 阻止下载脚本执行，先检查源码并按自己的组织安全策略授权脚本；不要全局降低执行策略。文件管理 → 选择文件 → 打开方式 → 本地软件。将显示的服务地址、授权码复制到助手，连接下载，再选择使用本机 Office 关联程序或指定 VS Code / Notepad++ 等可执行文件。代码文件不直接执行，必须选择编辑器。正常保存后点击回传，或勾选文件稳定后自动回传（3 秒检测、连续稳定后上传）。发生冲突或网络失败会停用自动回传、保留本地草稿。关闭窗口不删除草稿，需手动清理 `%LOCALAPPDATA%\IPSync\drafts`。不要打开不可信宏。助手要求 HTTPS，localhost HTTP 仅用于本机测试。暂不注册 ipsync:// 协议、不提供 EXE、未在 Windows 实机运行验证。

## 5. 安全和范围

- 授权限制为指定文件、连接和编辑方式，有效期 12 小时，最多同时保留 32 个会话；服务器重启、重新保存编辑器配置会撤销授权。授权在内存中，退出网页登录不自动撤销已经发出的本地授权。不要分享授权码。
- 写回前核对原始内容摘要及 WebDAV 强 ETag / GitHub SHA，使用原有条件写入及读回校验。连接配置变动、源文件变动时拒绝覆盖。网络请求超时可能已实际写入，需要刷新核对，不自动回滚。对 WebDAV 服务的条件写入支持有依赖；外部同步任务仍可能改写目标文件。
- WebDAV 外部 Office 和本地编辑最多 10 MiB，且不超过连接上限；GitHub 仍受配置的 1,000,000 字节最大值及分支保护约束。
- 外部编辑器会接收文件内容，不能接收远端账户密码或 GitHub Token。仅在可信服务使用，敏感文件应优先使用本地编辑器。Office 服务器是独立服务，容量、权限和许可证由它自己管理。
- 当前未在真实 ONLYOFFICE、Monaco 资源、Windows 或真实远端存储和 Docker 环境联调。浏览器测试通过内存页面与本地 HTTP 测试桥完成，而非真实外部服务。未提供完整 V1.7.3 运行状态迁移重测。

## 6. 升级

- 完整安装：`webdav-github-sync-v1.9.2.zip`
- 正常增量：`ip-sync-v1.9.2-update.zip`（正式 V1.9.1 → V1.9.2）
- 累计离线：`ip-sync-v1.7.3-to-v1.9.2-update.zip`（全部 app/ 源码）

两种升级包均不覆盖 `.env`、`config.yaml`、`compose.yaml`、`data/`，无需新增 Python 依赖。仅从正确的正式版本升级；如果仍在错误的重连分支，先备份并恢复正式 V1.9.0 / V1.9.1，不直接覆盖错误分支。

```bash
cd /opt/webdav-github-sync
(
 set -e
 package=/opt/ip-sync-v1.9.2-update.zip
 unzip -t "$package"
 docker compose stop
 umask 077
 tar -czf /opt/ip-sync-before-v1.9.2-$(date +%Y%m%d-%H%M%S).tar.gz app data config.yaml .env compose.yaml
 unzip -o "$package" -d .
 docker compose start
 docker compose logs --tail=100
)
```

V1.7.3 服务器只需将 package 改为累计包对应文件名。原镜像及容器存在时 IP Sync 本体可离线升级；ONLYOFFICE 和 Monaco 可选资源需另行准备。浏览器强制刷新。

## 7. 测试

383 项 Python 测试（原有365 + 新增18）及124项子测试通过；JavaScript 语法检查通过。Chromium 内存页面测试打开方式、编辑器配置、授权创建及撤销、390px 手机布局通过；真实 HTTP 接口测试本地授权下载/回传与撤销。ONLYOFFICE 回调使用模拟下载服务，Monaco 测试资源检测与后端编码保存，不表示真实编辑器已联调。

---

# IP Sync V1.9.1 — 跨存储空间复制与移动

基于恢复后的正式 V1.9.0 原始完整源码，非重连后错误的 V1.8.31 分支。

## 使用方法
在文件管理选择一个普通文件，点击复制或移动，在目标弹窗选择已保存的 WebDAV/GitHub 连接组；GitHub 可继续选择仓库和分支。通过目录列表进入已有目录，或者填写相对路径后点击打开目录。目标文件名默认沿用源文件名，可修改。确认源和目标位置后提交。

支持 WebDAV ↔ WebDAV、WebDAV ↔ GitHub、GitHub ↔ GitHub（含跨账号、仓库、分支）。原有同一空间的复制移动继续支持，重命名方式不变。文件内容按字节传输，不在浏览器中转，也不重新解析 Excel 或文本。仅支持单个普通文件，暂不支持文件夹递归、批量跨空间传输、直接传输到本地汇总表目录。GitHub 仍受 Contents API、分支保护及令牌权限限制。

## 安全与限制
- 不覆盖同名目标；先确认源版本，创建目标并逐字节读回校验，移动时再重新核对源版本和内容，然后才删除源文件。
- WebDAV 移动需要强 ETag；GitHub 使用 SHA。远端必须正确支持条件请求。两边非原子操作，删除失败或响应丢失时需要刷新确认，目标可能已复制；不自动删除目标回滚。外部程序仍可能同时修改文件。
- 只使用服务器保存的连接凭据，使用原有登录校验与写锁；移动任务使用中的文件可能导致后续同步失败，请先停用相关任务。
- 单文件大小不得超过两边较小的上限：WebDAV 为连接配置与 10 MiB 的较小值，GitHub 使用 max_file_bytes（最多 1,000,000 字节）。保留文件内容，不承诺保留远端修改时间、权限或 Git 历史。未实现后台大文件传输或断点续传。

## 升级
- 完整安装：webdav-github-sync-v1.9.1.zip
- 正常增量：ip-sync-v1.9.1-update.zip（仅从正式 V1.9.0 升级）
- 累计离线：ip-sync-v1.7.3-to-v1.9.1-update.zip（完整 app/）

两个升级包均不覆盖 .env、config.yaml、compose.yaml、data/。已核对 V1.7.3、V1.9.0、V1.9.1 的 Dockerfile、compose.yaml、requirements.txt 字节完全一致。原有源码挂载模式下不需要重建镜像或下载依赖。若仍安装错误分支，先按此前恢复方案完整备份并恢复正式 V1.9.0 再使用常规包。

```bash
cd /opt/webdav-github-sync
(
 set -e
 package=/opt/ip-sync-v1.9.1-update.zip
 unzip -t "$package"
 docker compose stop
 umask 077
 tar -czf /opt/ip-sync-before-v1.9.1-$(date +%Y%m%d-%H%M%S).tar.gz app data config.yaml .env compose.yaml
 unzip -o "$package" -d .
 docker compose start
 docker compose logs --tail=100
)
```

V1.7.3 服务器使用累计包，将 package 改为对应文件名。浏览器强制刷新。此次未在真实 Docker 或远端账号环境验证跨版本运行状态。

## 测试
365 项 Python 测试及 122 项子测试通过（新增 15 项跨存储测试），JavaScript 语法检查通过，Chromium 使用模拟远程存储验证同空间复制、WebDAV 到 GitHub 复制和移动、仓库分支与目录选择、手机布局及既有编辑器操作。没有在真实远端服务联调，旧 XLS 依赖未安装于本次测试环境，未单独验证 XLS 编辑。

---

# 历史版本 V1.9.0 及更早说明（仅供查阅）

# IP Sync V1.9.0 — 在线文件管理器首版

基于 V1.8.40 完整源码，新增独立「文件管理」导航，位于 DNS 管理下方；原有 DNS、VPS IP 分组、同步任务、系统设置、文件编辑器及持久化数据不变。

## 首版功能
- 左侧显示全部已保存的 WebDAV / GitHub 连接组，右侧提供文件工作区，使用服务器保存的连接配置，不接收浏览器传入的 URL 或 Token；修改连接请在系统设置保存后点击刷新连接。
- GitHub 支持查询已授权仓库和分支，默认优先选中保存的仓库/分支，切换不会改变同步任务配置。受保护分支、归档仓库及只读 Token 仍受 GitHub 自身权限约束。
- 目录浏览、返回上级、前进/后退、面包屑、刷新、当前目录关键字搜索，名称/类型/大小/修改时间排序，文件夹优先，复选框多选。WebDAV 显示服务端提供的大小和修改时间；GitHub Contents API 不返回文件修改时间，显示 —。
- 支持新建文件/文件夹、批量上传（每次最多 50 个文件）、拖拽上传、单文件下载、重命名、复制、移动、批量删除文件；普通文件可以是任意扩展名。支持的文本、CSV、Excel 文件复用原有在线编辑器，保存直接提交远程存储。未知格式可下载，文件内容不执行。
- GitHub 新建文件夹使用 .gitkeep 文件；每次文件修改产生独立提交。现阶段复制、移动限同一 WebDAV 连接或同一 GitHub 仓库/分支，以根目录相对路径指定目标；不自动创建缺失的目标目录（GitHub 按服务端行为）。目录级重命名、复制、移动、递归删除、批量下载、跨存储传输、文件历史和全盘搜索后续完善。
- WebDAV 传输上限为连接配置 max_download_mb 与 10 MiB 中较小值；GitHub 沿用配置 max_file_bytes（最多 1,000,000 字节）。在线编辑沿用 1 MiB 上限，并受更小的连接限制。文件通过有限大小的内存传输，不是大文件流式传输。单目录 WebDAV 最多显示 2000 项，GitHub Contents API 通常最多 1000 项，达到上限会提示。

## 安全机制
- 使用已有登录验证、CSRF 校验、应用内现代化确认框；仅已保存的连接可用。路径禁止 ..、反斜杠及控制字符。
- 不覆盖已存在目标；WebDAV 创建使用 If-None-Match，修改和删除需要强 ETag；GitHub 使用 SHA 校验。若 WebDAV 不提供强 ETag，删除/移动/修改会被拒绝。要求远端服务遵守条件请求。
- 复制成功并读取核对之后才删除源文件；删除前重新核对源版本和内容。非原子操作，若删除失败可能同时保留源和目标，提示人工核实。GitHub 移动/重命名通常产生两个提交。批量操作逐条执行，明确提示成功数与失败原因。
- 文件写入复用现有同步任务的 file_write_lock，避免同一进程同步任务同时写入；外部程序与定时任务仍可能后续覆盖。所有删除为永久删除，不提供回收站。

## 升级
- 常规增量：`ip-sync-v1.9.0-update.zip`（V1.8.40 → V1.9.0）。
- 累计离线：`ip-sync-v1.7.3-to-v1.9.0-update.zip`（完整 app/）。
- 完整安装：`webdav-github-sync-v1.9.0.zip`。

两种升级包均不覆盖 `.env`、`config.yaml`、`compose.yaml`、`data/`，不包含 Dockerfile 或 requirements.txt 更新。完整包的 Dockerfile、requirements.txt、compose.yaml 与 V1.8.40 完全一致。对于已挂载 app 源码的部署，无需重新构建镜像或重新创建容器。

按实际路径修改后执行：

```bash
cd /opt/webdav-github-sync
(
 set -e
 package=/opt/ip-sync-v1.9.0-update.zip
 unzip -t "$package"
 docker compose stop
 umask 077
 tar -czf /opt/ip-sync-backup-$(date +%Y%m%d-%H%M%S).tar.gz app data config.yaml .env compose.yaml
 unzip -o "$package" -d .
 docker compose start
 docker compose logs --tail=100
)
```

备份包含凭据，应妥善保存；浏览器 Ctrl+F5 强制刷新。累计升级请将 package 改为对应文件名。回滚本地程序不会撤销远端文件变更。

## 验证
- Python 全量测试：350 passed，122 subtests passed（包含新增文件管理测试）。
- Node JavaScript 语法检查通过；Chromium 通过模拟远端存储及真实 HTTP 后端桥接验证目录浏览、搜索、编辑器打开、新建、二进制上传、重命名、复制、下载、删除、仓库和分支切换、手机页面边界。
- 未连接生产 WebDAV/GitHub，未执行真实 Docker 部署及 V1.7.3 容器升级；浏览器测试使用本地注入资源与 HTTP 桥接，未逐一重跑所有历史浏览器脚本。旧 XLS 读取依赖 xlrd，本次本地环境未安装该依赖，Docker 依赖清单仍保留 xlrd，未测试旧 XLS 实际读取。


---

# IP Sync V1.8.40 — IP 分组单条编辑与跨账户新增记录

基于 V1.8.39 完整源码，保留原有紧凑分组、搜索、拖拽排序、批量编辑和持久化配置。

## 新功能
- 单独编辑：打开独立弹窗，预填该记录实际 IP、注释、代理状态；只提交有变化的字段，仅修改这条 DNS 记录，不影响同组其他记录或批量勾选状态。清空注释后保存即可。A/AAAA 类型保持原样，原 TTL 保留，开启代理时 TTL 自动。
- 添加新记录：位于添加绑定之后。可选择任何已保存的 Cloudflare 连接组，自动读取该账户下令牌可访问的主域名（不限于系统设置中选中的托管域名）。支持 A/AAAA、根域名 @、相对子域名、完整域名、通配记录、TTL、注释、代理开关；默认填写分组 IP，可修改。每次新增一条，允许在同一分组内连续添加来自不同账户的记录。
- 新增记录经二次确认后提交 Cloudflare，依据 API 返回的记录 ID 重新查询并验证 IP、代理、TTL、注释，再保存到当前 IP 分组。已有相同名称、类型、IP 的记录不重复创建，使用添加绑定即可。校验账户所属主域名、IP 类型、分组版本与容量（200条）。保留同名不同 IP 的其他记录。
- 如果新增请求结果不明确、远端记录未核实或本地保存失败，不盲目重试；请查询实际 DNS，并通过添加绑定恢复。远端写入和本地文件保存不是原子事务。
- 使用统一应用内确认框、响应式布局、明暗主题，无额外依赖。

## 升级
- 常规增量：`ip-sync-v1.8.40-update.zip`（V1.8.39 → V1.8.40）。
- 累计离线：`ip-sync-v1.7.3-to-v1.8.40-update.zip`（完整 app/）。
- 完整安装：`webdav-github-sync-v1.8.40.zip`。

两种升级包均不覆盖 `.env`、`config.yaml`、`compose.yaml`、`data/`，Dockerfile、requirements.txt 与 V1.8.39 相同。已挂载 app 源码的部署无需重构镜像。

按实际路径修改后执行：

```bash
cd /opt/webdav-github-sync
(
 set -e
 package=/opt/ip-sync-v1.8.40-update.zip
 unzip -t "$package"
 docker compose stop
 umask 077
 tar -czf /opt/ip-sync-backup-$(date +%Y%m%d-%H%M%S).tar.gz app data config.yaml .env compose.yaml
 unzip -o "$package" -d .
 docker compose start
 docker compose logs --tail=100
)
```

备份包含凭据，应妥善保存；浏览器 Ctrl+F5 强制刷新。回滚本地程序不撤销远端 DNS 变更。

## 测试与限制
- Python 全量测试：339 passed, 122 subtests passed。
- Node JavaScript 语法检查通过。
- 未连接实际 Cloudflare 账户、未执行生产 Docker 部署及 V1.7.3 实机累计升级；旧版历史浏览器脚本未全部重跑。

---

# IP Sync V1.8.39 — IP 分组紧凑布局与快速搜索

基于 V1.8.38 实际完整源码升级。仅修改前端 IP 分组导航、样式及版本标记，原 DNS 管理、记录绑定、持久化和 API 不变。

## 本版功能

- 左侧分组采用紧凑双行布局：第一行名称，第二行已保存的分组 IP 与记录数。过长的名称或 IPv6 使用省略号，桌面悬停可看完整信息。
- 分组列表独立纵向滚动，桌面上限为 520px（同时受窗口高度限制），移动端上限为 180px。顶部标题、新建、搜索及排序工具不随列表滚动。
- 搜索支持分组名称、已保存的分组 IP、部分匹配、大小写无关及多个空格分隔关键词组合查询；例如「韩国」「192.0.2」「韩国 VPS」。输入时实时筛选，不请求 Cloudflare API，不改变 DNS，不重新加载右侧记录。
- 显示命中数量/总分组数；无结果提示；点击 × 清除搜索（有内容时 Esc 亦可清除）。打开搜索结果后保留关键词，避免反复输入。筛选不自动切换当前正在编辑的分组。
- 为避免过滤时误移动隐藏分组，搜索期间禁用拖拽、上下移动及名称排序；清空搜索后恢复。原有持久化顺序不受搜索影响。
- IP 搜索匹配左侧分组所显示的 source_ip（初始或最近一次统一 IP），不扫描分组内部每条 DNS 的实时 IP。分组内存在多个不同实际 IP 时，仍需在右侧查看记录。

## 升级包

- 常规增量：`ip-sync-v1.8.39-update.zip`（V1.8.38 → V1.8.39）。
- 累计离线：`ip-sync-v1.7.3-to-v1.8.39-update.zip`（完整 app/）。
- 完整安装：`webdav-github-sync-v1.8.39.zip`。

两种升级包均不覆盖 `.env`、`config.yaml`、`compose.yaml`、`data/`。Dockerfile、requirements.txt、compose.yaml、.env.example 保持原版；已挂载 app 源码的部署不需要重新构建镜像。

按实际项目路径调整：

```bash
cd /opt/webdav-github-sync
(
 set -e
 package=/opt/ip-sync-v1.8.39-update.zip
 # V1.7.3 请改用累计升级包
 unzip -t "$package"
 docker compose stop
 umask 077
 tar -czf /opt/ip-sync-backup-$(date +%Y%m%d-%H%M%S).tar.gz app data config.yaml .env compose.yaml
 unzip -o "$package" -d .
 docker compose start
 docker compose logs --tail=100
)
```

备份含凭据，应妥善保存；升级后 Ctrl+F5 强制刷新。回滚本地应用不撤销已提交的远程 DNS 操作。

## 验证及限制

- Python：323 passed, 115 subtests passed。
- Node：ui.js 语法检查通过。
- Chromium：新建 30 个测试分组，验证紧凑行高、独立滚动、搜索栏固定、名称/IP 组合搜索、命中数量、无结果、清空、选择后保留关键词、搜索不调用 API、不改变持久化排序及移动端边界；通过。
- 重跑 V1.8.38 的 IP 分组浏览器回归脚本：跨账户查找、创建、重命名、取消删除、批量修改 IP/注释/代理、拖拽、名称排序、上下移动和移动端；通过。
- 未重跑全部历史浏览器脚本，未连接生产 Cloudflare 或实际 V1.7.3 Docker 容器。截图使用测试数据。


---

# IP Sync V1.8.38 — 全局现代化确认框

基于 V1.8.37 实际完整安装包修改。统一应用内确认、警告、危险操作及输入框，保留原有 API 参数、权限校验和业务逻辑。

## 本版改动

- 遍历 app/static 的 JavaScript、HTML，替换 ui.js 中 37 处原生 confirm 和 1 处 prompt；CodeMirror 的 2 处原生备用调用也替换为应用内组件。保留 CodeMirror 原有行内查找/替换交互，并统一其颜色、输入框及按钮样式。
- IP 分组重命名弹出带现有名称的输入框，自动选中内容，支持 Enter 保存、Esc 取消，非空校验及原有 100 字符上限。
- 普通确认使用主题蓝色，警告采用琥珀色图标，删除/清空使用红色图标及确认按钮。明确显示操作标题和操作内容，长列表可滚动，取消为默认焦点，右上角关闭等同取消。
- 覆盖文件删除、任务删除、连接组删除、DNS 记录增删改、代理切换、IP 分组删除及解绑、批量修改、保存/导入配置、立即同步、清空日志/历史、统计数据及来源清理、映射/命名规则恢复、退出及未保存文件保护等已有确认流程。
- 支持嵌套弹窗、明暗主题和移动端布局；异步确认取消不继续提交；避免多个确认请求共享同一确认结果。文件编辑器 Esc 关闭先检查未保存内容，CodeMirror 查找/替换窗口仍优先处理自己的 Esc。
- 不修改暂存表单内原本可直接撤销/取消的本地编辑行为。浏览器关闭标签页、刷新或离开网页时，仍使用浏览器强制的 beforeunload 未保存保护（网页不能自定义其外观）。

## 升级包

- 常规增量：`ip-sync-v1.8.38-update.zip`（V1.8.37 → V1.8.38）。
- 累计离线：`ip-sync-v1.7.3-to-v1.8.38-update.zip`（包含完整 app/）。
- 完整安装：`webdav-github-sync-v1.8.38.zip`。

两种升级包均不覆盖 `.env`、`config.yaml`、`compose.yaml` 或 `data/`。Dockerfile、requirements.txt、compose.yaml、.env.example 与 V1.8.37 字节相同；已挂载 app 源码的 Docker 部署无需重新构建镜像。

在原项目目录执行（按实际路径调整）：

```bash
cd /opt/webdav-github-sync
(
 set -e
 package=/opt/ip-sync-v1.8.38-update.zip
 # V1.7.3 设备请改为累计升级包路径
 unzip -t "$package"
 docker compose stop
 umask 077
 tar -czf /opt/ip-sync-backup-$(date +%Y%m%d-%H%M%S).tar.gz app data config.yaml .env compose.yaml
 unzip -o "$package" -d .
 docker compose start
 docker compose logs --tail=100
)
```

备份含凭据，妥善保存。浏览器 Ctrl+F5 强制刷新。回滚本地程序不会撤销已提交的远程 DNS 变更。

## 验证

- Python：323 passed, 115 subtests passed（新增原生弹窗扫描和 beforeunload 保留检查）。
- Node：ui.js 与 editor-vendor.js 语法检查通过。
- Chromium：跨账户查询、绑定、批量改 IP/注释/代理、排序；新增重命名预填、空值校验、Esc 取消、Enter 提交、删除取消不改数据、危险按钮焦点、移动端边界及零原生弹窗检查。
- Chromium + 本地真实 HTTP 文件接口：Excel 保存取消与确认、跨表编辑、CSV、TXT、JSON、查找、未保存 Esc 取消保护及移动端等回归通过。
- 历史浏览器测试脚本仍保留其当时的 UI 测试口径，本次使用 browser_v1838.py 与 browser_v1838_files.py 进行验证；未逐一重跑所有历史浏览器脚本。未连接生产 Cloudflare、WebDAV、GitHub 或实际 V1.7.3 Docker 容器。截图均使用测试数据。


---

# IP Sync V1.8.37 — IP 分组快捷管理

以 V1.8.36 完整安装包实际源码为基础。只调整 IP 批量管理、版本号和相关样式，保留其他功能及原分组文件。

## 使用方法

1. 打开系统设置 → DNS 托管配置 → 托管域名 → IP 批量管理。新建分组后输入 VPS 当前 IP，直接多选 Cloudflare 账户（默认全选，也可以取消单个账户或全部）。点击查询绑定此 IP 的记录，自动读取所选账户下令牌可访问的所有主域名及其 DNS 记录，不再手动选择主域名。
2. 按原始 A/AAAA 记录的 IP 精确匹配（不是代理节点的解析 IP）；匹配的未绑定记录默认全部勾选，允许取消单条，填写分组名称后点击绑定并创建分组。已绑定记录自动跳过，避免重复绑定；追加绑定时也采用相同方式，默认填入分组 IP。绑定动作不修改 DNS。
3. 左侧分组可通过拖动手柄调整顺序，点击“名称 ↑ / 名称 ↓”按名称重新排列（中文按浏览器中文排序，数字自然排序），也可使用上下移动箭头。操作立即保存至原 `data/dns-ip-groups.json` 数组顺序；无需迁移，重开窗口或重启后仍生效。名称排序是一次性重排，之后仍可拖动调整；新建分组追加到末尾。
4. 勾选需变更的 DNS 记录，直接填写目标 IP 或目标注释，或选择代理状态（不修改 / 已代理 / 仅 DNS），点击应用并确认。IP、注释留空不变；若需删除注释，点击“清空注释”明确指定。可同时变更三项。单独编辑会仅选中一条，并以占位提示显示现有值，不自动填充会被提交的值。提交后保留本次勾选范围。
5. 开启代理时 TTL 设为自动（1）；关闭代理时保留现有 TTL（如果此前自动则继续自动），只修改实际发生变化的字段。不支持代理的记录在提交前拒绝开启。未指定的字段及记录不直接写入。注意 Cloudflare 对同名多条 A/AAAA 的代理解析行为可能统一；以 Cloudflare 实际返回及域名行为为准。

## 安全与限制

- 查询、排序、绑定均不修改 DNS；真正写入仍需确认。保留旧版 record ID 精确绑定、账户归属、快照冲突校验、重复 IP 检测、部分失败逐条回读核实和安全锁。
- 若账户或域名读取失败，显示失败原因且界面阻止本次绑定；需要检查令牌权限或减少所选账户再查。全账户扫描不再受手动选 50 个主域名限制，域名多时耗时较长；仍限制每组 200 条、最多 100 组。跨账户操作不保证原子性，不自动回滚。暂不递归查 CNAME。自动 DNS 任务可能覆盖手动更改。
- 旧版 API scopes 参数仍兼容；自动查询使用 profile_ids。排序只保存分组顺序，旧版文件格式不变。注释最多 500 字符，实际套餐限制由 Cloudflare 决定。

## 升级

- 常规增量 `ip-sync-v1.8.37-update.zip`（V1.8.36 → V1.8.37）。
- 累计离线 `ip-sync-v1.7.3-to-v1.8.37-update.zip`（完整 app/）。
- 全新安装 `webdav-github-sync-v1.8.37.zip`。

两种升级包均不包含 `.env`、`config.yaml`、`compose.yaml`、`data/`；Dockerfile、requirements.txt、compose.yaml、.env.example 与 V1.8.36 字节相同。已有 app 源码挂载的部署无需重新构建镜像。请备份现有配置、源码及数据，按实际目录修改下列命令：

```bash
cd /opt/webdav-github-sync
(
 set -e
 package=/opt/ip-sync-v1.8.37-update.zip
 # V1.7.3 设备改为累计升级包路径
 unzip -t "$package"
 docker compose stop
 umask 077
 tar -czf /opt/ip-sync-backup-$(date +%Y%m%d-%H%M%S).tar.gz app data config.yaml .env compose.yaml
 unzip -o "$package" -d .
 docker compose start
 docker compose logs --tail=100
)
```

备份含凭据，妥善保管。Ctrl+F5 强制刷新。回滚本地程序不会撤销已提交至 Cloudflare 的 DNS 变更。

## 测试

- pytest 全量：321 passed, 110 subtests passed（含 4 个新增独立场景和 6 个继承回归场景）。
- Node JS 语法检查通过；Chromium 本地浏览器通过真实后端逻辑与模拟 Cloudflare API 测试：多账户自动查询、绑定、IP/注释/代理状态更新、单条清空注释、名称升降序、实际拖拽、上下移动及持久化、390px 移动端弹窗边界。
- 未连接生产 Cloudflare、WebDAV、GitHub 或实际 V1.7.3 Docker 容器验证。截图使用模拟数据。


---

# IP Sync V1.8.36 — VPS IP 跨账户批量管理

基于 V1.8.35 完整安装包升级。新增独立 IP 分组管理器，原 DNS 读取分组、文件编辑器、自动同步及定时任务逻辑保留。

## 使用方法

1. 在系统设置中保存 Cloudflare 账户 ID 与 API 令牌（Zone/Zone/Read，Zone/DNS/Edit；需要包含拟管理的域名）。
2. 展开 DNS 托管配置 → 托管域名 → DNS 记录读取方式旁的 **IP 批量管理**。
3. 新建 IP 分组，填写 VPS 当前 IPv4 或 IPv6，选择账户并点击读取主域名，勾选需要查找的域名。切换账户后已选范围保留，可继续添加其他账户的域名。
4. 点击查询绑定此 IP 的记录。查询 Cloudflare 原始 A/AAAA 记录的值，而非解析到的代理边缘 IP；包括根域名记录、普通子域名及通配记录。仅精确匹配该 IP，不查找 CNAME 链。勾选记录，填写分组名称，点击绑定并创建分组。本操作不修改 DNS。
5. 后续进入分组时重新读取实际绑定记录。勾选要修改的记录及“修改 IP”或“修改注释”，输入目标值并确认应用。两项可同时修改；不勾选的字段保持原值，勾选注释并留空表示清空注释。点击单独编辑只选中该条；解绑或删除分组仅删除本地关系，不删除 Cloudflare DNS。
6. 添加绑定可查询其他 IP 或域名、追加到当前组。每组最多 200 条，最多 100 组，每次查询最多 50 个主域名；跨组不允许重复绑定同一记录。若一组当前 IP 不一致，界面提示多个 IP，逐条显示实际值。

## 安全及数据

- 数据保存在 `data/dns-ip-groups.json`，自动原子保存；仅包含分组名称、IP、连接组标识、账户 ID 的摘要及 DNS 记录标识等，不保存 API Token。
- 绑定精确到 Cloudflare 账户、zone ID、record ID、名称和记录类型；同一名称有多个 A/AAAA 时，仅修改勾选且绑定的记录。若被删除重建或名称改变，需要重新查询和绑定，不自动匹配替代记录。
- 使用现有登录认证、CSRF 请求校验和 DNS 写入锁。修改前重新读取全部选中记录，验证快照、记录归属、IP 地址族及同名目标重复情况；只对选中的 ID 执行 PATCH 批量更新，未选择修改的字段、TTL、代理状态、标签不提交修改。
- 跨账户/域名写入不能组成一个全局事务；分域名提交，逐条重新读取验证并报告结果，不宣称全部原子成功、不自动回滚或重试。外部 Cloudflare 并发写入仍存在极短竞争窗口。
- 查询若部分域名失败，前端阻止绑定，需重新查询。已绑定记录读取失败时可单独解绑，不会对无法验证的记录写入。
- 现有自动 DNS 任务可能覆盖手动修改的同名记录；若同组用于 VPS 固定 IP，不建议同时配置自动优选任务。新建分组不会启用自动定时任务。
- 免费套餐注释长度实际由 Cloudflare 限制，后端最多接受 500 字符，超出账户允许长度时显示失败结果。

## 升级方式

- 常规增量：`ip-sync-v1.8.36-update.zip`（V1.8.35 → V1.8.36）。
- 累计离线：`ip-sync-v1.7.3-to-v1.8.36-update.zip`（含完整 app/ 源码）。
- 全新安装：`webdav-github-sync-v1.8.36.zip`。

升级包不覆盖 `.env`、`config.yaml`、`compose.yaml` 或 `data/`，不新增第三方依赖，不修改 Dockerfile、requirements.txt、compose.yaml 或 .env.example。已有源码目录挂载的容器不需要重建镜像或重新创建容器。

```bash
cd /opt/webdav-github-sync
(
 set -e
 package=/opt/ip-sync-v1.8.36-update.zip
 # V1.7.3 设备改用 /opt/ip-sync-v1.7.3-to-v1.8.36-update.zip
 unzip -t "$package"
 docker compose stop
 umask 077
 tar -czf /opt/ip-sync-backup-$(date +%Y%m%d-%H%M%S).tar.gz app data config.yaml .env compose.yaml
 unzip -o "$package" -d .
 docker compose start
 docker compose logs --tail=100
)
```

请按实际路径修改，备份文件包含凭据，应妥善保管。升级后 Ctrl+F5 刷新。回滚时停止容器、恢复备份再启动。回滚本地程序不会撤销已经提交的 Cloudflare DNS 变更。

## 测试结果

- pytest：311 passed，110 subtests passed（新增 6 项后端测试）。
- Node JS 语法及 Python 编译检查通过。
- Chromium 本地模拟 API（调用真实 IP 分组后端逻辑，模拟 Cloudflare）：跨两个账号三个域名查找并创建分组、批量更新四条记录、单独修改注释、390px 移动端窗口边界检查通过。
- 未连接生产 Cloudflare、WebDAV、GitHub，未实际运行 V1.7.3 Docker 容器验证累计升级。截图为模拟数据，不是生产账号数据。

---

# IP Sync V1.8.35 — 现代控制台与 DNS 通配记录排序

基于 V1.8.34 完整安装包，修改前端界面和版本标识，不改变 API、定时任务、DNS 写入、文件编辑及持久化逻辑。

## 更新内容

- 系统设置采用分组标题、带图标的紧凑模块卡片。桌面宽屏收起模块双列显示，展开模块占整行；窄屏改单列。保留原配置中的展开/收起状态、连接组切换、添加组以及高级 JSON 功能。模块折叠状态仍依照旧版机制需保存配置。
- 主导航调整为跟随系统主题的侧边栏，浅色主题为白底、蓝色选中态，深色主题为深色侧栏；移动端仍保留底部导航。设置页操作栏、卡片、输入框、任务区域、通用按钮与弹窗样式统一，减少强色按钮及边框的视觉干扰。危险操作保留红色文字及确认逻辑。
- DNS 读取区域将选择读取方式、读取操作、新增操作分组。读取 DNS 记录为主按钮；读取域名和新增记录组为次级按钮，窄屏自动换行。DNS 表格行高与名称字重优化。
- DNS 默认按记录名称自然升序排列，完整名称首标签为 `*` 的通配记录放在普通记录之后。点击名称切换降序时，普通记录和通配记录各自按降序排列，通配记录仍置底。其他列排序遵循原字段规则，不强制通配记录置底。仅改变展示顺序，不修改真实记录。

## 升级方式

- 常规增量：`ip-sync-v1.8.35-update.zip`（V1.8.34 → V1.8.35）。
- 累计离线：`ip-sync-v1.7.3-to-v1.8.35-update.zip`（完整 app/，不含 Docker 镜像）。
- 全新安装：`webdav-github-sync-v1.8.35.zip`。

两个升级包不包含 `.env`、`config.yaml`、`compose.yaml`、`data/`。本版不增加依赖，Dockerfile、requirements.txt、compose.yaml、.env.example 保持不变。对于已有 app/ 源码挂载的容器，不需重建镜像或重新创建容器。

```bash
cd /opt/webdav-github-sync
(
 set -e
 package=/opt/ip-sync-v1.8.35-update.zip
 # V1.7.3 设备改用 /opt/ip-sync-v1.7.3-to-v1.8.35-update.zip
 unzip -t "$package"
 docker compose stop
 umask 077
 tar -czf /opt/ip-sync-backup-$(date +%Y%m%d-%H%M%S).tar.gz app data config.yaml .env compose.yaml
 unzip -o "$package" -d .
 docker compose start
 docker compose logs --tail=100
)
```

请按实际路径修改，备份文件含凭据，应妥善保护。升级后 Ctrl+F5 刷新。回滚时停止容器、恢复备份后启动。

## 验证与限制

- pytest：305 passed，110 subtests passed；Node JS 语法检查通过。
- Chromium 模拟 API 浏览器测试通过：模块收起、展开、390px 移动端设置页面无横向溢出、DNS 名称升降序通配记录置底、其他排序、勾选与展开记录保留、注释代理开关、新增及筛选。其他主页面切换、主题切换无 JS 异常。
- 实际截图使用模拟数据。未连接生产 Cloudflare、WebDAV、GitHub，也未在 V1.7.3 实际 Docker 容器中验证迁移；未逐个验证所有专用弹窗或复杂任务配置组合。原自动同步新建记录注释继承限制未改变。

---

# IP Sync V1.8.34 — DNS 列排序与控制台界面优化

基于 V1.8.33 完整安装包增量修改，保持 DNS 操作 API、配置结构、同步逻辑和文件编辑功能。

## 更新内容

- DNS 记录默认按完整记录名称升序（不区分大小写，数字采用自然排序，例如 node2 在 node10 前）。托管域名列表也按名称升序展示。
- 托管域名、记录名称、类型、记录值、数量、代理状态、注释、TTL 均可点击表头切换升序/降序，当前排序列高亮并显示方向箭头。记录值按首个预览值自然排序，数量与 TTL 按数值排序；TTL 自动为 1，混合值升序时排在最后；代理按不适用、仅 DNS、部分代理、已代理排序。相等值按名称、域名、类型等稳定排序。
- 排序只调整前端展示，不提交 DNS 修改，不重置已选记录、展开详情或筛选。当前排序在同一账号面板重新读取时保留；刷新整个网页后恢复默认名称升序。表格可键盘操作，排序表头提供 aria-sort。
- 托管域名卡片、选中高亮、读取工具栏、表格密度和标题区优化；移动端可在表格内横向滚动。
- 新增 DNS 记录弹窗使用紧凑双列布局，域名/记录类型、TTL/代理配对，长文本单独一行；窄屏自动改单列。编辑记录组、读取分组及其他通用表单弹窗统一边框、标题分隔、底部操作按钮与遮罩；不改变各专用编辑器布局逻辑。
- 控制台卡片、按钮、导航选中态、输入框焦点等通用样式调整，保留现有蓝色品牌与深色主题。不是完整复刻 Cloudflare。

## 升级方式

常规增量包：`ip-sync-v1.8.34-update.zip`（V1.8.33 → V1.8.34）。累计离线包：`ip-sync-v1.7.3-to-v1.8.34-update.zip`（包含完整 app/）。全新安装包：`webdav-github-sync-v1.8.34.zip`。

两个升级包均不包含 `.env`、`config.yaml`、`compose.yaml`、`data/`。Dockerfile、依赖、compose.yaml、.env.example 均与 V1.8.33 一致；现有 app 源码挂载的部署不需要重建镜像或重新创建容器。累计包不是 Docker 镜像离线包。

```bash
cd /opt/webdav-github-sync
(
 set -e
 package=/opt/ip-sync-v1.8.34-update.zip
 # V1.7.3 设备改用 /opt/ip-sync-v1.7.3-to-v1.8.34-update.zip
 unzip -t "$package"
 docker compose stop
 umask 077
 tar -czf /opt/ip-sync-backup-$(date +%Y%m%d-%H%M%S).tar.gz app data config.yaml .env compose.yaml
 unzip -o "$package" -d .
 docker compose start
 docker compose logs --tail=100
)
```

实际路径按部署修改。备份包含凭据，注意保护；升级后 Ctrl+F5 刷新。回滚时停止容器恢复备份。

## 验证与限制

- Python pytest：305 passed，110 subtests passed。
- Node JavaScript 语法检查通过；Chromium 测试通过，验证默认排序、八个排序字段、升降序、选中记录及展开详情保持、注释与代理、编辑/新增/筛选、手机编辑窗口。测试为模拟 DNS API 配合真实后端计划函数，未连接生产 Cloudflare。
- 此版无自动 DNS 任务逻辑修改；V1.8.33 注释继承限制仍然存在。
- 未对所有页面与专用弹窗逐一做浏览器视觉验证；未在真实 Docker 容器及 V1.7.3 迁移环境验证。实际截图使用测试数据。


---

# IP Sync V1.8.33 — Cloudflare 风格 DNS 管理

以 V1.8.32 实际完整安装包为基准，保留自适应 Office 风格文件编辑器、定时任务、连接组、自动同步和数据目录。此次升级仅涉及 DNS 手动管理、样式及版本标识。

## 更新内容

- 从 Cloudflare DNS API 读取 `comment`（记录注释），在代理状态后的注释列展示；同一记录组存在不同注释时显示多种注释及类别数，悬停查看全部，展开记录查看每条的实际注释。
- 新增记录组、新增记录值及编辑 A/AAAA/CNAME/TXT 记录组均支持注释；展开记录可独立编辑或清空单条注释（包括其他 DNS 类型）。只修改注释时发送 comment PATCH，不改 IP、TTL 或代理；编辑记录组重建子记录时保留未修改的元数据，不覆盖显式修改或清空的注释。
- Cloudflare 风格 SVG 云朵：橙色「已代理」、灰色「仅 DNS」、琥珀色「部分代理」（同组多条记录状态不一致）。无需外网图标资源。
- 新增和编辑记录界面采用代理开关；开启代理自动设置 TTL 为 1（自动），TXT 与不支持代理的记录禁用开关。编辑记录组的改动先暂存，最终保存确认后才提交；原批量开启/关闭代理继续可用。
- DNS 列表保留按名称和类型分组、查看记录及批量操作，增加记录值预览、TTL、记录组/记录总数和注释筛选；清爽横线分隔、紧凑操作按钮、记录类型徽标、选中/悬停效果，兼容深色主题。移动端编辑窗口采用分行布局，宽表格内部横向滚动。

## 升级

常规增量包 `ip-sync-v1.8.33-update.zip`（V1.8.32 → V1.8.33）；累计离线包 `ip-sync-v1.7.3-to-v1.8.33-update.zip`（包含最新版完整 app/）；完整安装包 `webdav-github-sync-v1.8.33.zip`。

两个升级包均不含 `.env`、`config.yaml`、`compose.yaml`、`data/`。依赖、Dockerfile、compose.yaml、.env.example 与 V1.8.32 完全相同。现有源码挂载部署不需要重建镜像或创建新容器。累计离线包不是 Docker 镜像离线安装包。

```bash
cd /opt/webdav-github-sync
(
 set -e
 package=/opt/ip-sync-v1.8.33-update.zip
 # V1.7.3 设备改用 /opt/ip-sync-v1.7.3-to-v1.8.33-update.zip
 unzip -t "$package"
 docker compose stop
 umask 077
 tar -czf /opt/ip-sync-backup-$(date +%Y%m%d-%H%M%S).tar.gz app data config.yaml .env compose.yaml
 unzip -o "$package" -d .
 docker compose start
 docker compose logs --tail=100
)
```

部署路径按实际修改；备份包含凭据，请妥善保管。升级后 Ctrl+F5 强制刷新。回滚时停止容器并恢复备份。

## 测试与限制

- Python 全量 302 项回归通过（原 297 项、新 5 项）；JavaScript 语法检查通过。
- Chromium 通过测试 DNS 数据与实际后端计划函数，验证读取注释、混合代理与注释、编辑暂存、开关及 TTL 联动、新建、TXT 禁用、注释筛选、单条注释保存和手机布局。
- V1.8.32 文件编辑器真实本地 HTTP API 浏览器回归通过。
- Cloudflare 免费套餐单条注释最多 100 字符、付费套餐最多 500 字符；本版允许最多 500 字符输入，最终由 Cloudflare 校验套餐限制。
- 维持现有自动 DNS 同步策略，原记录被删除重建时新记录不自动继承被删除记录的注释。未改动自动任务的替换行为。
- 未连接生产 Cloudflare、Docker、WebDAV 或 GitHub 环境验证；截图是测试数据。累计包未在真实 V1.7.3 容器迁移验证。


---

# IP Sync V1.8.32 — 自适应 Office 风格文件编辑器

基于 V1.8.31 的实际完整安装包，仅修改文件编辑前端及版本标识；原有 WebDAV/GitHub/本地文件读写、冲突检测、定时任务、DNS 与同步业务不变。

## 改进

- CSV 默认采用表格视图，可在表格和原始文本之间切换，保留未保存内容。正确解析逗号、引号转义、带逗号/跨行字段、末尾空字段；表格保存仅替换修改过的字段，保留其他字段原始引号、行结束符、文件编码及 BOM。原始文本编辑混合换行时可能统一换行，需确认；未修改原始文本时切换不会改变文件。非标准逗号 CSV 或无法解析文件回退原始文本（分号及 Tab 分隔文件应使用文本方式）。不规则行缺少的单元格不允许直接编辑；可在原始文本中补列。超过 120000 个解析单元格时回退文本。
- XLSX/XLSM/CSV 使用统一的 Office 风格表格：顶部单元格地址及内容编辑栏（支持编辑跨行内容），根据内容预估列宽，列标题右侧拖动改变宽度，Shift+点击选择矩形区域并 Ctrl+C 复制 TSV，批量粘贴、撤销/重做、查找、行跳转、固定行号/列标题；实际列数优先显示，Excel 可手动显示原先预留的空白列。每次展示最多 500 行、前 40 列，保存最多 4000 个修改单元格。Excel 跨工作表保留草稿。XLS 仅查看。Excel 的复杂格式、宏等仍有原有保存风险，建议备份。未增加公式计算引擎、完整 Excel 格式渲染、增删行列、排序筛选功能。
- TXT、JSON、YAML、SH、MD 等保留离线 CodeMirror 5.58.3（MIT）。增加字号、当前行高亮、行列状态、自动换行开关、适应内容；保留搜索替换、按语言语法高亮、折叠、JSON 检查/格式化和 Ctrl+S。纯文本不强行语法着色。JSON 格式化可能改变数字精度、重复键或顺序，需确认。
- 窗口不再默认接近全屏。宽度根据最长文本行或表格列宽，按内容行数估算高度，工具栏/底栏高度由 ResizeObserver 动态测量；桌面默认最大 88% 视口高度、移动端 92%，内容超出时内部滚动。小文件保留必要工具栏最小宽高，长文件可手动最大化或还原。文本编辑过程避免窗口随每次输入抖动，点击“适应内容”可重新测量；列宽拖动及字号调整会重新适应。保留未保存关闭提醒。

## 升级

常规增量包：`ip-sync-v1.8.32-update.zip`（V1.8.31 → V1.8.32）。累计离线包：`ip-sync-v1.7.3-to-v1.8.32-update.zip`（最新版完整 app/）。完整安装包：`webdav-github-sync-v1.8.32.zip`。

两个升级 ZIP 不含 `.env`、`config.yaml`、`compose.yaml`、`data/`。Dockerfile、compose.yaml、requirements.txt、.env.example 与 V1.8.31 字节一致；无需新依赖、额外容器或镜像重构，继续使用源码挂载。累计离线包并非 Docker 镜像离线安装包。

```bash
cd /opt/webdav-github-sync
(
 set -e
 package=/opt/ip-sync-v1.8.32-update.zip
 # V1.7.3 设备改用 /opt/ip-sync-v1.7.3-to-v1.8.32-update.zip
 unzip -t "$package"
 docker compose stop
 umask 077
 tar -czf /opt/ip-sync-backup-$(date +%Y%m%d-%H%M%S).tar.gz app data config.yaml .env compose.yaml
 unzip -o "$package" -d .
 docker compose start
 docker compose logs --tail=100
)
```

路径按实际部署修改。备份包含认证配置，请妥善保管。升级后 Ctrl+F5 刷新浏览器。回滚时停止容器并恢复备份。

## 测试和限制

Python 297 项全量回归通过（本次后端仅更新版本标识）；JS 语法检查通过。Chromium 真实本地 API 桥接测试通过：118 行表格、多工作表保存、撤销重做、矩形复制、列宽拖动、CSV BOM/引号/混合换行原样保留、跨行单元格编辑、表格/文本切换、短文件自适应、最大化/还原、CodeMirror 查找、CRLF 与移动端。截图使用测试数据，不是用户实际文件。浏览器使用本地 HTTP API 桥接和注入真实资源，尚未在真实 Docker、WebDAV/GitHub 服务或生产 CSP 下验证，也未实际重新执行 V1.7.3 迁移。环境 DNS 无法解析 npm registry，无法取得 Univer/Monaco/Tabulator；本次采用本地现有 CodeMirror 和自研表格，不是完整 Office/VS Code 应用。所有运行资源已包含在完整包及累计包中，增量包依赖 V1.8.31 已有的 CodeMirror 静态资源。


---

# IP Sync V1.8.31 — 文件编辑器 2.0

基于 V1.8.30 实际完整安装包迭代。仅更新文件管理界面、文件读取/保存能力及版本标识；同步、DNS、调度和配置逻辑保持原样。

## 新功能

- 文件编辑器使用接近全屏的独立工作区。标题、工具栏、工作表标签和保存区域固定；内容单独滚动，移动端自动适配。
- 文本/代码使用本地 CodeMirror 5.58.3（MIT），按需加载，不依赖外部 CDN。支持原有 TXT、MD、CSV、SH、JSON/JSOM、YAML/YML，提供行号、语法高亮（按类型）、括号匹配、代码折叠（按类型）、搜索替换、撤销重做、折行、Ctrl+S、JSON 格式检查/格式化、未保存提醒。保留 UTF-8、UTF-8 BOM、GB18030 和一致的原始换行格式；混合换行修改后统一，需要确认。JSON 格式化重新序列化可能改变数字精度、重复键和键顺序，需要确认。编辑不执行脚本。
- XLSX/XLSM 使用本地轻量表格工作区，每次最多读取 500 行、前 40 列，固定行号及列字母，滚动编辑、跳转行、区域内查找、TSV 批量粘贴、修改标记、撤销重做。工作表标签切换和区域切换时保留所有未保存草稿；一次保存全部工作表修改。旧 XLS 只读。含跨行或内嵌 Tab 的引号单元格不支持批量粘贴，拒绝整批操作，避免错列。CSV 仍使用文本编辑器。
- 保留内容摘要校验、GitHub SHA、WebDAV 强 ETag 条件写入和共用文件写入锁。切换区域时检查文件版本，若外部文件已改变则拒绝加载并保留当前草稿；保存失败不会自动丢弃修改。
- 保留原有 1 MiB 文件、32 MiB 解压、4000 格每次保存、2 MiB 请求限制；更大工作表按区间读取。仅原工作簿中指定单元格增量修改；复杂图表、宏及特殊 Excel 特性仍可能有损，保存前须确认并备份。当前不是完整 Excel 应用，未提供排序筛选、范围拖选复制、结构性增删行列、列宽调整或修改差异视图。编辑器依赖采用现有环境可取得的 CodeMirror 5 和自研表格，未引入 Monaco/Tabulator。

## 升级

常规升级包：`ip-sync-v1.8.31-update.zip`（V1.8.30 → V1.8.31）。累计离线升级包：`ip-sync-v1.7.3-to-v1.8.31-update.zip`（包含最新版全部 app/）。完整安装包：`webdav-github-sync-v1.8.31.zip`。

两个升级包不覆盖 `.env`、`config.yaml`、`compose.yaml` 或 `data/`。Dockerfile、compose.yaml、requirements.txt、.env.example 与 V1.8.30 原包字节一致，沿用源码挂载方式；此前 V1.8.30 声明与 V1.7.3 环境一致，本版未新增 Python 依赖、不需重构镜像。累计包不是镜像离线安装包。

```bash
cd /opt/webdav-github-sync
(
 set -e
 package=/opt/ip-sync-v1.8.31-update.zip
 # V1.7.3 设备使用 /opt/ip-sync-v1.7.3-to-v1.8.31-update.zip
 unzip -t "$package"
 docker compose stop
 umask 077
 tar -czf /opt/ip-sync-backup-$(date +%Y%m%d-%H%M%S).tar.gz app data config.yaml .env compose.yaml
 unzip -o "$package" -d .
 docker compose start
 docker compose logs --tail=100
)
```

请按实际安装路径修改上面路径。浏览器 Ctrl+F5 刷新；备份包含认证信息，请安全保管。回退时停止容器，恢复备份后启动。

## 验证

Python 全量回归 297 项通过；JS 语法检查通过。Chromium 使用真实本地 HTTP API 桥接、注入通过认证读取的真实前端资源（当前环境限制浏览器直接访问本地 HTTP 地址），验证 118 行表格完整加载、弹窗无外层溢出、跨工作表编辑/撤销重做/保存、CodeMirror 搜索、CRLF 文本保存与移动端尺寸。另验证原工作簿公式和样式保留及新资源未登录拒绝访问。未在真实 Docker、WebDAV 或 GitHub 上部署验证，未重新执行 V1.7.3 迁移；浏览器实际按需资源请求及生产 CSP 下的行为尚待部署验证。


---

# IP Sync V1.8.30 — 分钟监控策略与表格筛选 IP

基于 V1.8.29 实际完整源码。

## 监控设置

全局监控间隔、重试间隔、普通任务独立轮询/重试间隔、DNS 关联任务完成后延迟以及首页轮询说明改为分钟。支持小数，按秒精度四舍五入；旧配置不迁移、不改变真实执行频率（1200 秒显示 20 分钟，30 秒显示 0.5 分钟，10 秒显示 0.16666667 分钟）。独立任务留空仍继承全局。重试次数、网络请求超时、DNS 筛选时间周期不变；网络超时仍以秒为单位。高级 JSON、YAML、API 内部时间值仍以整数秒存储，以保持所有旧版兼容。

## 表格筛选 IP

系统设置 → DNS 托管配置 → 批量链接生成 → 按照 IP 拆分 → 读取表格并筛选 IP。

- 可选择已配置的本地/WebDAV XLSX 汇总任务、优选汇总手动来源，也可直接指定本地或 WebDAV XLSX 路径、连接组和工作表（1 起始）；保留手动粘贴方式。
- 已有来源复用保存的表格字段映射；直接指定文件自动识别第一行常见表头，IP 列必须唯一，其他字段可缺省。自定义模板先在优选汇总添加来源并配置字段。原始测速表没有日期时也能读取，日期筛选不可用。
- 点击读取表格获取最新数据；可以筛选国家/地区、日期（全部或最近 1/3/7/15/30 天）、IP 关键词、最大延迟、最低平均速度；没有对应列则禁用相关筛选。所有条件同时生效。延迟和速率支持常见带单位值换算；没有单位的值分别视为 ms、MB/s。
- 可按原顺序、最新日期、最快速度或最低延迟排序。过滤后按 IP 去重，按排序取前 N 个，默认最多1000；显示实际筛选数量和计划导入数量。每页显示100条。源表有效记录超过50000行时拒绝读取，不静默截断。无效 IP、0.0.0.0 和 :: 跳过。
- 一键导入到原粘贴列表，默认替换，可勾选追加（总输入不超过1000条）。再选择命名组/映射标签并确认拆分。表格来源筛选结果只在当前弹窗中保存；不会自动修改表格、DNS、统计快照或配置。原始链接和生成结果仍仅在浏览器处理。

## 升级

常规升级包 `ip-sync-v1.8.30-update.zip`（V1.8.29 → V1.8.30），累计升级包 `ip-sync-v1.7.3-to-v1.8.30-update.zip`（包含全部 app/）。两者不覆盖 .env、config.yaml、compose.yaml 和 data/。Dockerfile、compose.yaml、requirements.txt、.env.example 与 V1.7.3 实际安装包完全一致，保留原容器/镜像时可离线升级。

```bash
cd /opt/webdav-github-sync
(
 set -e
 package=/opt/ip-sync-v1.8.30-update.zip
 # V1.7.3 设备替换为 /opt/ip-sync-v1.7.3-to-v1.8.30-update.zip
 unzip -t "$package"
 docker compose stop
 umask 077
 tar -czf /opt/ip-sync-backup-$(date +%Y%m%d-%H%M%S).tar.gz app data config.yaml .env compose.yaml
 unzip -o "$package" -d .
 docker compose start
 docker compose logs --tail=100
)
```

浏览器 Ctrl+F5 强制刷新；回退时停止容器并恢复备份。备份含认证信息，需妥善保管。累计包不会修复网络故障，须先通过控制台或局域网将升级包传入服务器。

## 验证与限制

Python 回归与新增测试、JavaScript 语法、Chromium 模拟交互通过。实际 XLSX 测试覆盖自定义字段、国家清理、无日期表、数值单位、只读读取；模拟浏览器验证分钟设置、真实 XLSX 解析结果筛选、导入以及原有链接功能。截图使用示例数据。未连接真实 Docker、WebDAV、Cloudflare 或实际手机；未重新执行 V1.7.3 完整运行状态迁移测试。


---

# IP Sync V1.8.29 — 按 IP 拆分链接

基于 V1.8.28 实际完整源码，仅调整批量链接生成前端、版本标识及说明，不改变同步、DNS 推送、文件管理和统计逻辑。

## 使用

系统设置 → DNS 托管配置 → 批量链接生成。

1. 粘贴原始 VLESS 链接模板，点击「按照 IP 拆分」。
2. 粘贴纯 IP 列表（每行一个，或以空格、逗号、分号分隔，支持中文标点）。支持 IPv4、IPv6，IPv6 生成时自动加方括号。自动规范化并去重，保留首次出现顺序；出现无效 IP 时须修正后才能确认。不接受附带端口、测速备注或域名的行。每批最多1000个输入项，预览显示前30条，生成全部有效地址。
3. 如已配置命名分组，在弹窗内选择本批次使用的命名组，也可选择单一规则。IP 不包含域名的运营商和地区关键词，故不自动判断归属；所选命名组绑定的标签自动引用，其余映射组可为本批次手动选择，不指定则留空。旧版域名标签、完整域名、子域名引用均使用完整 IP。数字/字母序号按本批次及既有规则计算。
4. 点击「确认拆分」。已填有效模板时直接生成；未填模板时保留 IP 列表，填写后点击生成链接。可复制全部或下载 TXT。原有「读取分组记录」按钮切回 DNS 模式。

仅替换 @ 后地址及 # 后 URL 编码名称，不修改 UUID、端口、SNI、Host 或其他参数。IP 列表、所选标签、原始链接及结果只保存在当前页面内存，保存配置或刷新网页可能清空，不发送至 API 或写入服务器。不会读取或修改 Cloudflare 记录。实际连接能力取决于原有服务配置，未进行连接实测。

## 升级

常规升级包：`ip-sync-v1.8.29-update.zip`（V1.8.28 → V1.8.29）。累计升级包：`ip-sync-v1.7.3-to-v1.8.29-update.zip`（完整 app/）。二者均不覆盖 `.env`、`config.yaml`、`compose.yaml` 或 `data/`。与 V1.7.3 的 Dockerfile、compose.yaml、requirements.txt、.env.example 字节一致；保留原容器和镜像时无需联网构建。

```bash
cd /opt/webdav-github-sync
(
 set -e
 package=/opt/ip-sync-v1.8.29-update.zip
 # V1.7.3 设备改用 /opt/ip-sync-v1.7.3-to-v1.8.29-update.zip
 unzip -t "$package"
 docker compose stop
 umask 077
 tar -czf /opt/ip-sync-backup-$(date +%Y%m%d-%H%M%S).tar.gz app data config.yaml .env compose.yaml
 unzip -o "$package" -d .
 docker compose start
 docker compose logs --tail=100
)
```

浏览器 Ctrl+F5 刷新。回退时停止容器并恢复备份。备份含认证信息，请妥善保管。服务器若仍失联，须先通过控制台或局域网传入升级包；升级不修复网络故障。

## 验证

296 项 Python 回归测试通过（另有110项 subtests），JavaScript 语法检查通过。Chromium 使用模拟 API 验证旧 DNS 命名分组生成、新 IP 生成、IPv4/IPv6 校验与去重、IPv6 方括号、独立编号、映射标签、取消保护、切换 DNS 模式、未填写模板时导入、配置不包含 IP/链接以及390px手机布局。截图来自实际前端渲染，使用示例地址。未实测真实 Docker、Cloudflare、手机或链接连接；本次未重新运行 V1.7.3 完整运行状态迁移测试。


---

# IP Sync V1.8.28 — 优选汇总表格字段自定义

基于 V1.8.27 实际完整源码。新增优选汇总的本地及 WebDAV XLSX 字段配置；原有 TXT 字段设置、普通同步和 DNS 任务逻辑不变。

## 使用

运行总览 → 优选汇总状态 → 选择 XLSX 来源 → 表格字段设置。

- 读取工作表名称及真实样本；选择工作表、表头行、数据起始行（均从 1 开始显示）。
- 按表头自动匹配或下拉指定日期、IP、国家、延迟和平均速度列。日期、IP、国家必填且各字段不能使用同一列；延迟及平均速度可以不提取。
- 右侧实时显示清理后的样本，下方展示原始表格。日期显示为 yyyy/mm/dd；原表数据不变。
- 保存后点击统计周期重新读取。每个来源的设置独立持久化于 data/quality-summary.json；更改设置后清除该来源旧统计缓存，避免混用。
- 统计、详情、复制和国家删除共用配置。删除按该工作表的数据起始行及 IP、国家列识别，删除全日期匹配行；保留标题、表头和其他工作表。继续执行文件版本保护、复杂公式/表对象保护。
- 已自定义的列记录表头；后续若选中列的表头改变或工作表不存在，统计停止并提示重新配置。不能识别表头完全不变但实际内容含义改变的情况，请自行核对样本。未自定义的来源沿用旧版自动识别（A 日期、B IP、国家等按表头查找）。可恢复自动识别。
- 样本最多显示前 256 列，从数据起始行起最多扫描 100 行、展示前 8 条非空样本。仅支持当前优选汇总原有 XLSX 格式，不新增其他表格格式。日期必须是有效日期才能参与周期统计。字段配置不会修改普通任务或 DNS 任务配置。

## 升级

常规包：ip-sync-v1.8.28-update.zip（V1.8.27 → V1.8.28）。累计包：ip-sync-v1.7.3-to-v1.8.28-update.zip（包含全部 app 程序文件）。二者均不覆盖 .env、config.yaml、compose.yaml、data/。Dockerfile、compose.yaml、requirements.txt、.env.example 与 V1.7.3 字节一致。已有镜像及容器可离线升级。

```bash
cd /opt/webdav-github-sync
(
 set -e
 package=/opt/ip-sync-v1.8.28-update.zip
 # V1.7.3 设备改用 /opt/ip-sync-v1.7.3-to-v1.8.28-update.zip
 unzip -t "$package"
 docker compose stop
 umask 077
 tar -czf /opt/ip-sync-backup-$(date +%Y%m%d-%H%M%S).tar.gz app data config.yaml .env compose.yaml
 unzip -o "$package" -d .
 docker compose start
 docker compose logs --tail=100
)
```

刷新浏览器 Ctrl+F5。回退时停止容器并恢复备份。备份包含敏感信息，请妥善保管。

## 验证

296 项 Python 测试全部通过（原有 290 项、新增 6 项）。实际生成 XLSX 测试自定义列、指定工作表、非首行表头、国家删除、旧统计保护、配置变更及持久化；Chromium 通过模拟 API 和实际解析函数验证桌面交互、390px 移动宽度、预览、保存后重开、统计。JavaScript 语法检查通过。V1.7.3 原始配置加载及运行环境文件一致性检查通过。未实测真实 Docker、远程 WebDAV 服务、完整 V1.7.3 运行状态迁移及真实手机。


---

# IP Sync V1.8.27 — TXT 字段排序与手动提取模板

以 V1.8.26 实际完整源码为基础。本次只调整优选汇总 TXT 设置、解析及预览，不改变普通同步和 DNS 任务。

## 使用方法

- 运行总览 → 优选汇总状态 → 选择 GitHub TXT → TXT 字段设置。
- 字段拆分模式：读取样本，指定国家、延迟、平均速度或忽略。通过每行左侧六点手柄上下拖拽，也可聚焦手柄使用上下方向键。IP 固定首项。拖拽仅改变字段展示及预览顺序，不会改变原始文本字段位置、字段用途、源文件、国家明细固定列顺序或删除匹配逻辑。顺序随字段配置保存。
- 手动编辑规则模式：选择实际样本，点击「复制当前样本到模板」，选中其中的实际值，再点击 IP、国家、延迟、平均速度或忽略内容按钮，将实际值替换为占位符。也可直接输入模板或套用示例。模板里的其他字符是必须匹配的固定文字；空白匹配一个或多个空白字符。不是正则表达式，不执行用户代码。
- 例如 `104.18.36.53 #新加坡| 延迟77.93| 8 速度67MB/S` 对应 `{ip} #{country}| 延迟{latency}| {ignore} 速度{speed}`。验证后得到 IP `104.18.36.53`、国家 `新加坡`、延迟 `77.93`、速度 `67MB/S`。`{ignore}` 可以重复使用。模板必须以 `{ip}` 开头，其余三个有效字段各出现一次，字段之间要有固定分隔内容。每个 TXT 来源只支持一套解析方式及模板。没有匹配到模板、分隔文字不一致或数值无效的行，不统计也不删除。
- 手动模板模式也可拖拽字段预览顺序。验证使用已读样本，不会重复下载 GitHub 文件。预览、正式统计和删除共用后端模板解析。保存后点击「读取全部」更新统计，原始 TXT 不会因为设置而被重写。旧字段位置配置无需迁移。

## 升级

常规增量包 `ip-sync-v1.8.27-update.zip`；V1.7.3 累计包 `ip-sync-v1.7.3-to-v1.8.27-update.zip` 包含全部 15 个 app 文件。均不覆盖配置或数据。两版本 Dockerfile、compose.yaml、requirements.txt、.env.example 字节一致。

```bash
cd /opt/webdav-github-sync
(
 set -e
 package=/opt/ip-sync-v1.8.27-update.zip
 # V1.7.3 设备改用 /opt/ip-sync-v1.7.3-to-v1.8.27-update.zip
 unzip -t "$package"
 docker compose stop
 umask 077
 tar -czf /opt/ip-sync-backup-$(date +%Y%m%d-%H%M%S).tar.gz app data config.yaml .env compose.yaml
 unzip -o "$package" -d .
 docker compose start
 docker compose logs --tail=100
)
```

浏览器 Ctrl+F5；无需重建镜像或下载依赖，前提是旧镜像和容器仍在。回退时停止容器，从备份恢复 app；如需要恢复旧配置和状态，再恢复相应文件。备份含敏感信息，妥善保管。

## 测试

实际运行 290 项 Python 自动化测试（原 284 项 + 6 项），全部通过。JavaScript 语法检查、Chromium 模拟 API 的旧版字段设置回归及新版拖拽、模板编辑、验证、保存、重新打开、手机宽度测试通过。V1.7.3 原配置加载、优选汇总来源初始化、Docker 运行文件一致性已验证。本次未复测完整跨版本监控基线、真实 Docker、远程服务或实际手机触摸；旧 XLS 未实测。手动模板只支持单行固定分隔文字、最多 1024 字符，不支持任意正则、多种格式自动匹配。模板模式不会试图猜测缺失字段。

---

## 之前版本说明

# IP Sync V1.8.26 — TXT 样本映射及国家名称清理

基于 V1.8.25 实际完整源码。只修改优选汇总字段识别、显示和同国家删除识别；不改变普通同步、DNS 执行、链接生成等逻辑。

## 使用

1. 运行总览 → 优选汇总状态，选择 GitHub TXT 来源，点击 TXT 字段设置。
2. 弹窗自动读取最多 12 条非空样本。默认采用已有的字段分隔设置，也可切换空格、竖线、逗号、分号等方式或填写自定义分隔符，再点击读取样本。空格、Tab 等纯空白设置沿用原有按连续空白切分的规则。
3. 选择一个实际样本行。左侧按文本顺序显示字段内容；IP 固定第一项，其余字段可选择国家/地区、延迟、平均速度或忽略。程序会优先回显适用的旧配置，否则根据明确标签、单位提供建议；没有可靠匹配时需手动选择。选择同一用途的新位置会自动取消旧位置。
4. 右侧显示清理后预览，核对后保存字段设置，再点击读取全部。字段设置及已保存统计仍使用原有持久化文件。只支持一套字段布局；字段数量不符、缺失或无法识别的行继续跳过，不参与删除。不同格式混用时请选择对应布局，不自动猜测各行字段位置。

示例：`104.18.36.53 #新加坡| 延迟77.93| 8 速度67MB/S`，分隔方式选空格。自动建议第 2 项国家、第 3 项延迟、第 4 项忽略、第 5 项平均速度。输出 `104.18.36.53 / 新加坡 / 77.93 / 67MB/S`。

- 本地及 WebDAV XLSX、GitHub TXT 的国家名称统一清理外围连接符、常见国家标签与多余空格。德国、德国|、#德国视为同一国家；不拆分国家名称内部的词或连接符。保留正常延迟及速度单位。
- 原文件不因读取、预览或保存设置而修改。确认删除国家时，按照清理后的国家名识别匹配记录，原有版本冲突保护及空行整理继续有效。
- 旧统计若含未清理的国家键，须点击周期/读取全部后再查看或删除，避免旧统计和新版删除范围不一致。

## 安装与升级

提供完整安装包、V1.8.25 → V1.8.26 常规增量包和 V1.7.3 → V1.8.26 累计包。累计包包含完整 15 个 app 程序文件。升级包均不覆盖 .env、config.yaml、compose.yaml 或 data/。V1.7.3 与新版 Dockerfile、compose.yaml、requirements.txt、.env.example 逐字节一致。

```bash
cd /opt/webdav-github-sync
(
  set -e
  package=/opt/ip-sync-v1.8.26-update.zip
  # V1.7.3 设备使用 /opt/ip-sync-v1.7.3-to-v1.8.26-update.zip
  unzip -t "$package"
  docker compose stop
  umask 077
  tar -czf /opt/ip-sync-backup-$(date +%Y%m%d-%H%M%S).tar.gz app data config.yaml .env compose.yaml
  unzip -o "$package" -d .
  docker compose start
  docker compose logs --tail=100
)
```

浏览器 Ctrl+F5 强制刷新。原有容器、镜像仍在时无需重建镜像或下载依赖。备份含认证信息，妥善保管。累计包不能修复服务器网络故障。

## 验证结果

284 项 Python 自动化测试（含 8 项新增测试）及 106 项子测试通过；JavaScript 语法检查通过。Chromium 使用真实前端与本地模拟接口验证样本、字段选择、实时预览、保存、国家统计及 390px 布局。原 V1.8.24 浏览器场景亦通过（样本接口测试桩按新协议更新）。V1.7.3 原配置加载及统计来源初始化通过，Docker 运行环境文件一致。未连接真实远程服务、实际 Docker 或手机设备；未重新实测旧 XLS 解析。
# IP Sync V1.8.25 — 优选汇总明细清理

基于 V1.8.24 完整源码。仅清理优选汇总查看及复制的延迟、平均速度字段；不改变同步、DNS、原始文件内容或国家删除判断。

- `195.24|` → `195.24`；`延迟:195.24ms｜` → `195.24ms`；`平均速率:18.35MB/S|` → `18.35MB/S`。清理常见前缀、全角字符、外围连接符、冗余空格，保留正常单位（不混淆 MB/s 和 Mbps）。
- 空值、负值、无法确认的单位、多个数值等歧义内容显示 `—`，不猜测数值。IP 及国家统计与原版一致。
- 新统计快照保存清理后的明细；旧快照打开时同样自动清理，无需重新读取源文件。单条复制、全部明细复制均使用清理后的值。源文件及删除范围、版本冲突校验不变。

## 两种升级包

- `ip-sync-v1.8.25-update.zip`：V1.8.24 → V1.8.25，仅包含修改后的程序及说明、测试。
- `ip-sync-v1.7.3-to-v1.8.25-update.zip`：V1.7.3 → V1.8.25，完整最新版 app/，可离线跨版本升级。后续每次发布均应提供这两种升级包。

## 升级

```bash
cd /opt/webdav-github-sync
(
  set -e
  package=/opt/ip-sync-v1.8.25-update.zip
  # V1.7.3 的设备改用 /opt/ip-sync-v1.7.3-to-v1.8.25-update.zip
  unzip -t "$package"
  docker compose stop
  umask 077
  tar -czf /opt/ip-sync-backup-$(date +%Y%m%d-%H%M%S).tar.gz app data config.yaml .env compose.yaml
  unzip -o "$package" -d .
  docker compose start
  docker compose logs --tail=100
)
```
浏览器 Ctrl+F5。保留配置和数据目录，无需重建镜像、重新创建容器或下载依赖。累计包只更新 app 和说明；服务器失联仍需先通过控制台或局域网恢复访问才能传入升级包。详细跨版本说明见累计包内 `UPGRADE-1.7.3.md`。

## 实际验证
270项原有测试及新增6项，共276项 Python 自动化测试通过；JS 语法检查通过。比较 V1.7.3 与 V1.8.25 的 Dockerfile、compose.yaml、requirements.txt、.env.example 完全一致。使用旧版实际代码生成模拟 GitHub / WebDAV 汇总任务配置和状态，再用新版加载，任务键保持一致、未变化文件跳过上传、配置和状态保持原样，历史数据库可初始化。未执行真实 Docker、远程服务或浏览器端到端测试；环境缺少 xlrd，旧 XLS 未实测。

---

# IP Sync V1.8.24 — 优选汇总管理与任务内联历史

基于 V1.8.23 实际源码。仅更新程序及网页，不新增依赖，不重构 Docker 镜像。

## 新功能
- 首页普通同步任务、DNS 任务点击历史记录时，将历史面板插到当前任务下方。刷新状态保留位置；历史页码、清空、DNS IP 明细和保留期限不变。
- 优选汇总来源：可选择已启用的本地 XLSX、WebDAV XLSX 或 GitHub TXT 同步任务，也可点击「手动指定」，从已保存连接组浏览或填写路径、选择工作表（1 = 第一张）。手动来源独立持久化，移除来源不删除文件。现有任务无需重新设置。
- XLSX 统计仍按 A 列日期、B 列 IP、国家/地区表头进行，延迟及平均速度按表头自动识别；未找到的字段显示 —。周期仍为 1、3、7、15、30 天，含今天。国家统计按唯一 IP，明细来自同一次统计的快照。
- GitHub TXT 没有可靠的日期字段，提供「读取全部」，不虚构日期。第一次请打开「TXT 字段设置」，读取前5行样本，核对分隔符、字段总数（含 IP）及国家、延迟、平均速度的实际位置。例如 `1.1.1.1 #32ms 韩国 18.35MB/S`：空格分隔，总数4，延迟2、国家3、速度4；IP固定第1项，兼容旧 # 格式及新格式。常见源表 E/F/I 列的组合可提供预填建议，仍需用户确认。空字段被原同步逻辑省略，因此字段总数不符或无法识别的行会跳过并保留，不会删除。仅支持 UTF-8 TXT；无分隔符/不规则混排文本请先整理。
- 各国家行增加「查看」「删除」。查看明细提供 IP、延迟、平均速度，搜索、每页100行、复制单个IP、整行、全部IP或全部明细。旧缓存没有明细时需重新点击周期/读取全部。
- **删除操作范围是该文件当前工作表（TXT为整个文本）内该国家的所有可识别有效IP行，不限当前统计日期范围。** 弹窗显示实际可删除行数并要求二次确认；XLSX 删除整行、清理空白行、更新简单筛选和表对象范围，其他工作表保留。含公式、合并单元格、图表、图片、数据验证等复杂结构的工作簿/目标表拒绝删除。TXT 保留其他国家及未识别的非空行，清除空行，统一 LF，保留 UTF-8 BOM（如果有）。删除后统计自动重算。
- 删除前重新读取，核对统计时文件内容摘要，文件有变化则拒绝；GitHub 使用最新 SHA，WebDAV 使用强 ETag（服务端缺失或锁定则拒绝，不绕过锁），本地使用原子写入。与自动同步共享文件写锁；写入后核对结果。外部程序仍可能在本地核对和原子替换间修改文件；建议先停止其他写入者。网络故障导致提交结果未知时，重新读取确认。
- 删除不直接改 Cloudflare，也不改变普通同步任务的监控基线；之后同步或手动强制同步可能重新加入这些 IP。删除前建议复制明细或备份源文件。若要避免被补回，应修改源数据或停用相关任务。
- `data/quality-summary.json` 保存手动来源、TXT 字段配置和最新快照明细（含实际IP，不含认证凭据）。普通自动刷新不重新读取文件。相同文件的其他来源缓存可能仍显示旧快照，需手动刷新，旧摘要不会通过删除校验。

## V1.8.23 → V1.8.24 升级
```bash
cd /opt/webdav-github-sync
docker compose stop
cp -a app app.v1.8.23.bak
unzip -t /opt/ip-sync-v1.8.24-update.zip
# 校验成功后执行：
unzip -o /opt/ip-sync-v1.8.24-update.zip -d .
docker compose start
docker compose logs --tail=100
```
浏览器 Ctrl+F5。保留 `.env`、`config.yaml`、`compose.yaml`、`data/`，无需新增 Python 依赖或重建容器。

## 验证
原有262项及新增8项，共270项 Python 自动化测试；Chromium 模拟接口验证普通/DNS历史位置（含状态刷新）、国家明细和删除、手动浏览来源、TXT字段设置及390px移动端。JavaScript语法检查通过。真实 GitHub、WebDAV、Cloudflare、Docker、实际手机未联调。旧XLS未实测，本次汇总管理只支持 XLSX 和 GitHub TXT。

---

# IP Sync V1.8.23 — DNS IP 变更历史（30天）

基于 V1.8.22 实际完整源码；不新增依赖、不重建镜像、不修改原有 DNS 筛选、补足及上传逻辑。

## 使用方式
首页 → DNS 管理状态 → 对应任务的「历史记录」→ 每条执行记录的「IP 明细」。
- 六组快照：执行前原有 IP、本次筛选 IP（附可用的日期及网速）、删除 IP、新增 IP、最终 IP、旧 IP 补足。
- 每组支持复制 IP，并可复制全部明细；PC 三列两行布局，手机单列滚动。
- 保存自动、手动、无变化、无记录及失败的 DNS 任务执行。全量上传中同一 IP 被删除后重建，会同时出现在删除及新增列表中。保守上传按实际批处理操作统计。
- 空筛选结果不会写 DNS；原有与最终快照为同一次只读查询结果。
- 提交成功响应后记录已确认的删除及新增；写入后的最终 IP 来自重新读取 Cloudflare。如果提交超时，标为结果未知，仅展示计划变更，不把计划当成实际操作。如果核验失败，显示已读取的真实最终 IP（若读取失败则未知），并保留预期集合供对比。
- 仅 DNS 自动化任务的执行历史包含这些快照（包括首页手动执行 DNS 任务）；系统设置中手工编辑 DNS 记录不在此历史范围内。预览不会新增历史。

## 保留与兼容
- DNS 历史改为最近 30×24 小时，后台和查询时自动删除过期行；每页 50 条，支持单任务清空及二次确认。普通同步任务历史仍保留7天。
- 原 `data/dns-history.sqlite3` 自动增设 `ip_details` 字段，不清空仍在保留期限内的旧记录。升级前未保存 IP 快照的记录仅能查看原统计，已被旧规则清理的历史不能恢复。
- 清空仅删除当前任务的历史，不改变 DNS、配置、同步状态、日志或本地文件。旧 IP 可复制用于人工核对，不自动恢复。
- 历史明细与任务结束一起写入 SQLite，程序在写入历史前被强制终止时可能遗漏该次记录。历史不包含 API Token，不写入运行状态接口；请保护 data 目录及备份。

## V1.8.22 → V1.8.23 升级
```bash
cd /opt/webdav-github-sync
docker compose stop
cp -a app app.v1.8.22.bak
# 可选：备份既有 DNS 历史数据库（如果存在）
if [ -f data/dns-history.sqlite3 ]; then
  cp -a data/dns-history.sqlite3 data/dns-history.sqlite3.v1.8.22.bak
fi
unzip -t /opt/ip-sync-v1.8.23-update.zip
# 检查成功后执行：
unzip -o /opt/ip-sync-v1.8.23-update.zip -d .
docker compose start
docker compose logs --tail=100
```
浏览器强制刷新。增量包仅包含修改后的 app 文件和 README.md，不覆盖配置、数据、容器或依赖。

## 验证
原有254项自动化测试（其中1项历史保留规则按新需求更新）及新增8项，共262项通过。JavaScript语法检查通过；Chromium 模拟接口验证历史弹窗、旧记录、未知提交状态和390px移动布局。未在真实 Docker/Cloudflare 环境联调；旧 XLS 解析未实测。

---

# IP Sync V1.8.22 — DNS 黑名单及不足数量保护

基于 V1.8.21 完整源码。没有新增依赖、数据库表或 Docker 配置；原任务和历史兼容。

## 国家筛选
- 黑名单始终排除配置中的国家，`all_countries: true` 不再绕过黑名单。黑名单为空表示不排除任何国家。网页选择全部国家时仍可设置排除名单，并显示摘要；白名单逻辑不变。
- 国家采用原有精确匹配（忽略大小写及首尾空格）。升级前曾在黑名单下配置但被全部国家开关隐藏的国家，现在会实际生效，请核对。

## DNS 数量保护（默认自动生效）
- 本地汇总文件不存在、WebDAV 源文件返回 HTTP 404，或筛选结果为空：只读取 DNS 统计，不增删记录；显示无记录，历史说明原因。其他网络、权限或表格解析错误仍为失败且不写 DNS。
- 筛选数量大于零但不足配置数量：保留本次按日期、同日网速排序选出的 IP，再用现有 DNS 中同类型、非占位、未重复的旧 IP 补足。补足按记录 ID 排序保证稳定，当前表格中最新已知国家不符合筛选条件的旧 IP 不参与补足。未知归属的旧 IP 可保底，不能保证它满足国家或日期条件；不会虚构 IP，也不恢复之前已经删除的旧记录。
- 筛选数量达到设定值：完全按本次选择更新，不额外保留旧 IP。保守模式只提交差异；全量模式重建补足后的目标集合。全量自动执行在签名及实际 IP 集合一致时继续跳过重建，否则正常核对更新。
- 例如原 5 条，重建后的表格只有 1 个不同的新 IP：保守上传删除 1、增加 1、保留 4，最终 5；全量上传删除 5、创建 5，最终 5。若可补足的旧 IP 不足，最终仍可能少于 5。
- 0.0.0.0 与 :: 仍可读取及统计，但不参与新 IP 筛选或旧 IP 补足。零结果时仍保留已有占位记录。
- 首页筛选数仅代表本次实际筛选结果；预览显示旧 IP 补足及预计最终数，执行历史备注记录补足数量。成功执行的自动无变化记录仍遵循旧版历史保留规则。

## 升级 V1.8.21 → V1.8.22
```bash
cd /opt/webdav-github-sync
docker compose stop
cp -a app app.v1.8.21.bak
unzip -t /opt/ip-sync-v1.8.22-update.zip
unzip -o /opt/ip-sync-v1.8.22-update.zip -d .
docker compose start
```
刷新浏览器。增量包不覆盖配置、认证、数据或 Compose。请先预览再手动执行。已经丢失的 DNS 记录需要从备份或历史测速数据恢复，不会凭空恢复。

## 验证
254 项 Python 自动化测试通过（7 项新增，4 项原测试适配新版数量保护）；Chromium 模拟交互验证全部国家黑名单设置、清空、切换白名单及补足预览通过；JavaScript 语法检查通过。真实 Cloudflare、WebDAV、Docker 未联调，XLS 未实测。

---

# IP Sync V1.8.19 — 独立映射分组与紧凑命名弹窗

以 V1.8.18 完整安装包为基础。此版本只修改链接命名配置、对应校验及前端布局；不修改同步任务、DNS 筛选上传及连接参数替换逻辑，不增加 Python 依赖。

## 使用说明

1. 在系统设置 > DNS 托管配置 > 批量链接生成，点击「域名关键词映射」。通过页签切换运营商、地区或新增自定义分组。
2. 每组独立匹配域名第一段；完整域名关键词精确匹配。同组最长关键词优先、同长度按组内列表顺序。各组可分别匹配同一域名，例如 `zdxhk.example.com` 同时匹配运营商「电信」和地区「香港」。未匹配的独立组返回空字符串，预览提示「未匹配」。旧版全局标签仍按最长匹配、未匹配用完整域名的规则处理。
3. 点击「命名规则」，类型下拉框选择「映射组 · 运营商」「映射组 · 地区」等，组合自定义文字和数字/字母序号。无自动连接符。例如运营商组 + 数字序号 + 自定义 `|` + 地区组 + 自定义 `|8443` 得到 `电信1|香港|8443`。
4. 确定只应用当前弹窗的草稿，再点击系统设置「保存并应用」持久化。取消不修改原配置。已引用的分组不能删除；改名不影响引用，因为按稳定 ID 保存。每个 DNS 账户独立配置。
5. 原有平铺映射在网页打开时自动展示为「运营商」及「地区」两组：zdx/zlt/zyd/dx/lt/yd/ct/cu/cm 等完整关键词归入运营商组，其余归入地区组；不自动修改既有命名规则，旧版全局映射继续保留。可自行调整或添加分组。保存后才写入分组配置。每账号最多20组、合计100条映射、40个命名项。
6. 两个弹窗采用紧凑单行表格式布局，共用表头、缩小间距，右侧预览独立滚动，手机端自动换行。原始链接不写入配置或日志。

## 增量升级（V1.8.18 → V1.8.19）

将 `ip-sync-v1.8.19-update.zip` 放在 /opt，执行：

```bash
cd /opt/webdav-github-sync
docker compose stop
cp -a app app.v1.8.18.bak
# 如果已经存在网页配置，建议同时备份（含认证信息，限制访问权限）
umask 077
if [ -f data/web-config.yaml ]; then cp -a data/web-config.yaml data/web-config.yaml.v1.8.18.bak; fi
unzip -o /opt/ip-sync-v1.8.19-update.zip -d .
docker compose start
```

浏览器 Ctrl+F5 刷新。无需重新构建镜像、无需重新创建容器。升级包只覆盖 app 内6个文件，不覆盖用户配置或 data 目录。回退时如已保存新版分组配置，请一并恢复备份的旧配置（旧版校验不接受新版分组结构）。

## 验证

- 232 项原有 Python 回归测试 + 4 项新增配置测试，合计236项通过。
- JavaScript 语法检查通过。
- Chromium 模拟 API 测试：旧配置拆分展示、分组独立匹配、取消保护、命名组引用、生成结果、保存、引用删除保护、390px移动端无横向溢出。旧版命名交互回归也通过。
- 截图使用模拟 DNS 数据；未连接真实 Cloudflare、Docker 或手机环境，未验证生成链接的实际网络连接。

---

# 历史版本说明

# IP Sync V1.8.18 — 批量链接配置弹窗优化

基于 V1.8.17 完整源码，保留原有同步、DNS 和链接生成逻辑。

## 更新内容

- 批量链接生成主界面仅显示两个设置入口：域名关键词映射、命名规则，并显示配置摘要。
- 两个独立弹窗采用左侧编辑、右侧实时预览的布局，手机端上下排列，顶部标题与底部操作始终可见，内容可滚动。
- 映射增删、恢复默认、命名项增删、排序、数字及字母递增递减和示例全部保留。
- 弹窗内修改使用独立草稿。点击确定应用当前账户；取消、关闭或 Esc 不改变原配置。配置变更后旧生成结果失效，需重新生成。
- 点击系统设置的「保存并应用」持久化，现有各账号的映射及命名规则不需要迁移。原始链接和生成内容不保存。

## 从 V1.8.17 升级

将增量包放在 /opt，执行：

```bash
cd /opt/webdav-github-sync
docker compose stop
cp -a app app.v1.8.17.bak
unzip -o /opt/ip-sync-v1.8.18-update.zip -d .
docker compose start
```

浏览器 Ctrl+F5 强制刷新。仅替换程序及版本标记，不覆盖 .env、config.yaml、compose.yaml、data；不需要重建镜像或新增依赖。

## 验证

- Python 232 项自动化测试通过。
- JavaScript 语法检查通过。
- Chromium 模拟 API 浏览器交互验证：弹窗独立草稿、取消保护、空值验证、确定后刷新预览、字母递减、链接生成、配置保存、390px 手机宽度及底部确定按钮可见。
- 截图来自实际前端代码，使用模拟数据；未在真实 Cloudflare、Docker 或手机环境联调。

---

## 历史版本说明

# IP Sync V1.8.15 更新说明

基于 V1.8.14，修复 DNS 读取时可能遗漏占位记录的问题。

- `0.0.0.0`（A）及 `::`（AAAA）作为 Cloudflare 已保存的记录原样读取、计数、查看；不会因为它们不是可连接的公网地址而忽略。
- 读取全部、按设置读取、设置分组内的记录选择、DNS 任务选择已有记录、批量链接生成共享完整的 Cloudflare DNS 记录清单。先分页读取所选 Zone 的未筛选清单，再本地按名称/类型/关键词匹配；未勾选分组仍不会显示，重复记录 ID 不会重复计数。
- DNS 详情与自动任务的现有记录读取也采用同一完整清单，避免搜索接口只返回部分记录时误计数。分页优先依据 total_count、total_pages 和实际 per_page，明显不完整或重复 ID 时提示错误，不以部分清单执行删除。
- 仅改变记录读取方式，不改变自动任务的源表格筛选、保守/全量上传、空结果保护等既有规则。读取记录不会主动修改 0.0.0.0 或 ::。如果后续执行已启用的 DNS 更新任务，仍会按照原有规则更新其目标组。
- 当账户有大量 DNS 记录时，单个任务的完整清单读取可能比原先的精确查询耗时更长。Cloudflare API 如果本身未返回某个记录，程序无法凭空恢复它；请先选择「读取全部」，检查对应域名是否已保存以及是否存在 API 分页/权限错误。

## 升级（V1.8.14 → V1.8.15）

```bash
cd /opt/webdav-github-sync
docker compose stop
cp -a app app.v1.8.14.bak
unzip -o /opt/ip-sync-v1.8.15-update.zip -d .
docker compose start
```

刷新网页，点击系统设置中的「读取 DNS 记录」。升级包仅包含 app 下的四个变更文件，不覆盖配置、凭据及 data 目录。无需新增依赖、构建镜像或重新创建容器。

## 测试及限制

228 项 Python 自动化测试通过（原有 222 项回归测试中 3 个测试文件调整了对读取 API 调用方式的断言，新增 6 项测试），ui.js、login.js 语法检查通过。新增测试覆盖 0.0.0.0、::、普通 IP 混合记录、全部/分组读取、详情读取、分页、占位记录计数与空筛选保护。未连接真实 Cloudflare、Docker 或浏览器端到端联调，不能确认实际账户中缺失记录的根因。未改变 V1.8.14 的其他功能限制。

---

以下为旧版说明，若有冲突以最新版本为准。

# IP Sync V1.8.14 更新说明

基于 V1.8.13 完整源码，保留原有任务、连接组、DNS 读取分组、历史记录与 Docker 镜像。

## 1. 文件管理器

所有原有文件浏览入口（WebDAV 源文件、WebDAV 目标文件、GitHub 目标文件、本地表格、DNS 表格来源）均可新建、查看/编辑、删除文件。仍保留选择路径、目录导航及搜索。新建文件在当前目录中；选择源/目标路径仍遵循原任务格式限制。

- TXT、MD、CSV、SH、JSON（亦兼容 JSOM 扩展名）、YAML/YML：普通文本编辑，UTF-8、UTF-8 BOM、GB18030。新建默认 UTF-8。脚本仅作为文本，不执行；CSV 按原始文本编辑，不自动重排。
- XLSX：新建空白工作簿，已有工作簿可逐单元格查看和修改、切换工作表及分页。数字和以 = 开头的公式按相应类型保存，IP 保留为文本。每页最多100行，最多前40列；默认至少显示16列空白区域。仅修改选中的单元格。暂不提供完整 Excel 的格式/图表编辑。
- XLSM：查看和编辑已有工作簿，加载时要求 openpyxl 保留 VBA 数据；复杂图表、宏签名、扩展对象等不能保证完整保留，保存前应备份。不能新建含真实宏的 XLSM。
- XLS：可查看和删除旧格式文件，现有依赖 xlrd 不支持写入，不能直接新建或覆盖编辑。建议先用 Excel 转存 XLSX。当前测试环境未安装 xlrd，Docker 镜像原有依赖仍包含它。
- 所有文件编辑操作上限1 MiB（仍受 GitHub 原有配置上限限制），工作簿解压总量上限32 MiB，JSON 请求上限2 MiB。文件夹不提供删除/重命名操作，不访问本地配置和凭据目录；本地文件限制在 data/local-tables/。删除前明确确认。GitHub 使用 SHA；WebDAV 使用强 ETag 条件写入/删除及创建条件，若服务端不支持或锁定（412/423），拒绝不安全覆盖，不强制解除第三方锁。修改前检查内容摘要，远程写入后核验。文件管理与本程序同步写入共用锁，外部进程仍可能造成并发风险。自动任务可能重新创建或覆盖手工修改的目标文件。

## 2. 输出组合取消自动 #

IP 后保留一个空格，不再自动插入 #。如配置 H 列、F 列（后缀 MB/S，小数位2）：

```
48.36.136.55 HKG 18.36MB/S
```

如果需要 #，将其作为首个非空字段的前缀手动配置。IP 去重同时兼容历史带 # 格式和新格式。升级不会重置监控基线，不会主动重写所有历史 IP；手动同步或源数据发生变化后，当前提取的 IP 按任务既有去重规则更新。未出现在本次数据中的旧 IP 保留原样。真实预览和分隔符帮助与新规则一致。

## 3. 新登录页

采用本地 CSS 渐变背景、淡网格、玻璃风卡片、密码眼睛及深色模式。沿用 .env 的 WEBUI_USERNAME/WEBUI_PASSWORD。表单登录建立 HttpOnly、SameSite=Strict 会话 Cookie，24小时有效，重启进程清除会话；右上角退出可撤销当前会话。每分钟最多20次失败尝试。明确传入 Basic 认证头的旧 API 客户端仍兼容，但不再主动发起浏览器 Basic 登录弹窗。若旧浏览器缓存 Basic 认证，可使用无痕窗口或清除站点认证数据。HTTPS 反向代理部署建议在 .env 中设置 WEBUI_SECURE_COOKIE=true 并重新创建容器（无需构建镜像）；HTTP 局域网默认不设置 Secure，仍须注意明文传输风险。不要直接暴露公网。

## 4. DNS 托管配置第三个模块：批量链接生成

每个托管账户下独立折叠，默认收起，折叠状态随保存配置持久化。先在托管域名的「设置分组」勾选需要的分组并确定；然后在批量链接生成点击「读取分组记录」，使用当前账户选中分组的 DNS 名称。同名 A/AAAA 等记录合并为一个名称，不按 IP 数量重复生成。没有分组条件或读取部分失败时提示重新读取。通配符等不适合作为连接地址的名称需从分组排除。

粘贴完整 VLESS 模板，命名规则支持变量：{original} 原名称（先 URL 解码）、{domain} 完整域名、{subdomain} 域名第一段、{index} 序号。默认 `{original} · {subdomain}`。可用例如 `优选 | {subdomain} | 8443`。生成结果一行一条，@ 后的域名逐一替换，# 后的名称重新 URL 编码。原 UUID、端口、query 参数（包括 SNI 和 Host）不修改；如果你的服务要求 SNI 跟随目标域名，需要自行调整模板或生成结果。链接模板、生成结果均只存在浏览器内存，不写入日志、服务器配置或持久化存储。支持复制全部、下载 TXT。不修改 DNS，不会自动上传到 GitHub。当前只支持带 @、端口的 VLESS 模板。

## 升级（1.8.13 → 1.8.14）

```bash
cd /opt/webdav-github-sync
docker compose stop
cp -a app app.v1.8.13.bak
unzip -o /opt/ip-sync-v1.8.14-update.zip -d .
docker compose start
```

浏览器强制刷新，使用原账号登录。升级包仅覆盖 app/ 程序文件，不覆盖 .env、config.yaml、compose.yaml 或 data/。无需新增依赖、构建镜像或重新创建容器。初次部署使用完整包。

## 测试

222 项 Python 单元测试通过（原214项，7项输出格式断言随需求更新，新增8项）；JavaScript 语法检查与 Chromium 模拟交互通过，涵盖文件新建、文本保存、删除、分组域名去重、URL 编码、密码眼睛。登录认证及文件 API 使用本地实际 HTTP 服务测试。未进行真实 Docker、WebDAV、GitHub、Cloudflare 环境联调；旧 XLS 和真实宏工作簿未实测，实际文件写权限及 ETag 支持由服务端决定。界面截图均为模拟数据。

---

# 历史版本说明（以下为发布时的行为，最新以 V1.8.14 为准）

# V1.8.13 — DNS 读取分组

在系统设置 → DNS 托管配置 → 托管域名，选择「按设置读取」并点击「设置分组」。左侧勾选分组控制读取范围，点击名称编辑，添加/删除分组不会改变 DNS 记录。右侧可以添加关键词、精确域名，也可以读取账户中已选托管域名的记录后多选。多个勾选分组取并集，重复记录只显示一次；未勾选或无条件时拒绝读取，不会自动读取全部。每个账户独立保存。旧版读取条件显示为默认分组，确定并保存后转换为新版结构。

分组内的「新增记录组」复用现有 DNS 新增弹窗，填写域名、类型、记录值、TTL 及代理状态，二次确认后立即写入 Cloudflare，成功后加入当前分组并刷新可选记录。取消分组设置不会撤销已经创建的 DNS 记录。指定域名仍按完整名称匹配，包含该名称下的所有记录类型，不按记录类型限制。读取分组只影响系统设置中的浏览范围，不影响 DNS 自动任务。

最多20个读取分组，每组最多50个关键词及50个指定域名，已勾选分组去重后最多200个条件。分组确定后需点击保存并应用持久化。原有认证、任务、历史与配置保留，无新增依赖。

## 从 V1.8.12 升级

```bash
cd /opt/webdav-github-sync
docker compose stop
cp -a app app.v1.8.12.bak
unzip -o /opt/ip-sync-v1.8.13-update.zip -d .
docker compose start
```

刷新网页；无需重新构建镜像。升级包只覆盖 app 文件。测试：209项原有回归测试及5项新增单元测试通过，JavaScript 语法检查、模拟 Chromium 交互（旧设置迁移、多分组、勾选、嵌套新增、取消、移动端宽度）通过。未使用真实 Cloudflare 或 Docker 联调。

---

# V1.8.12 更新说明（基于 V1.8.11）

## 新功能

1. 所有现有文件浏览入口统一使用文件管理器式弹窗：WebDAV 源/目标、GitHub 目标、本地汇总、DNS 表格来源。支持当前目录搜索、面包屑、上一级、刷新、单击选中文件再确认（或双击），取消不修改原路径。仍可手动输入新文件路径。浏览从原路径的父目录开始；该目录不存在时可返回根目录。沿用原有只读目录接口和权限范围，不增加网络写入操作。
2. CSV 分隔符、TXT 字段分隔符旁新增「用法 / 示例」，点击弹窗中的示例即可填入相应值。CSV 分隔符用于读取 CSV，需与文件实际分隔符一致（单字符，Tab 可填 `\t`）；字段分隔符只用于 TXT 备注字段之间的拼接，可留空或使用多个字符。IP 与备注之间的 ` #` 不变。
3. DNS 国家名称：全部国家/指定国家，后者显示已选前五项，超过五项加「等」。设置弹窗显示已配置国家，支持每行单独输入、添加、删除；点击「读取表格国家」按执行策略的文件、工作表、国家列及连接组读取，勾选即可加入。确定后再保存并应用，取消不改变原国家配置。国家仍按旧版兼容格式存储，黑白名单规则不变。
4. 普通任务源工作表、目标工作表及 DNS 工作表，网页统一使用 1 代表第一张，2 代表第二张；仍支持工作表名称。CSV 只能选第一张。新建汇总文件时请选择第一张或填写名称。为保证已保存的配置、监控指纹和导入导出兼容，底层 JSON/YAML 的 sheet、target_sheet 数字继续从 0 开始，网页自动换算，无须迁移配置。高级配置区域也注明此区别。
5. DNS 托管配置：外层总折叠，内层「托管账号」「托管域名」分别独立折叠。组名称、认证信息、请求超时位于托管账号框内。每个连接组独立保存折叠状态；点击保存并应用后长期保留。

## 从 V1.8.11 升级

```bash
cd /opt/webdav-github-sync
docker compose stop
cp -a app app.v1.8.11.bak
unzip -o /opt/ip-sync-v1.8.12-update.zip -d .
docker compose start
docker compose logs --tail=100
```

浏览器 Ctrl+F5 强制刷新；手机重新打开页面或清理页面缓存。增量包包含完整 app/ 源码，不覆盖 .env、config.yaml、compose.yaml 或 data/。无新依赖，不需要重新构建镜像或创建容器。

## 验证范围

从 V1.8.11 完整安装包修改。209 项原有 Python 测试全部通过；JavaScript 语法检查通过。Chromium 内存页面使用实际 HTML/CSS/JS 与模拟 API 验证文件浏览（WebDAV、GitHub、本地及 DNS 本地文件入口）、搜索、选择及取消、工作表编号转换与无效 0 输入恢复、分隔符示例、国家手动填写与读取勾选/取消、折叠独立性，以及 390px 手机弹窗边界。截图使用模拟数据。环境阻止真实浏览器网络导航；未进行真实 Docker、Cloudflare、WebDAV、GitHub 和手机联调，XLS 解析未单独实测。目录列表及文件类型筛选仍沿用现有后端接口限制；文件浏览不支持文件上传、重命名或删除。

---

# V1.8.11 更新说明（基于 V1.8.10）

## DNS 记录组编辑

系统设置 → DNS 托管配置 → 托管域名 → 读取 DNS 记录。记录组操作栏新增「编辑记录组」，保留原来的「查看记录」和「删除记录组」。弹窗重新读取当前组的所有子记录，可修改同一托管域名内的完整记录名称、类型，以及各条记录的值、TTL 和小黄云状态；可新增、删除子记录，也可统一 TTL 或全部开启/关闭小黄云。

所有修改在浏览器暂存，取消不产生写入。保存前二次确认，后端按账户、托管域名、原名称、原类型、记录 ID 和最新快照校验，目标同名同类型组已存在时拒绝隐式合并。未改变的记录不写入；同类型修改优先 PATCH，类型变更或相互交换值时可能删除并重新创建相关记录，保留适用的备注、标签等属性。一次提交使用 Cloudflare Batch API，单批最多200项变更。数据库事务并不保证全球 DNS 传播原子化。

支持 A、AAAA、CNAME、TXT；CNAME 仅允许一条，TXT 禁止代理。开启代理时 TTL 自动为1；TTL 可选1或60~86400秒。至少保留一条子记录，全部删除请使用原「删除记录组」。托管域名（Zone）固定，不支持直接跨 Zone 迁移。重建记录会改变记录 ID，类型专属属性可能重置。原名称关联的自动化 DNS 任务不会自动改名；如需长期保持新名称，请同步修改或停用对应任务。按设置读取时，改名后如果新名称不匹配原读取范围，需要修改读取设置或切换读取全部才能看到它。

保存成功后自动刷新当前读取范围。校验失败保留编辑弹窗并显示错误。多人并发操作时，快照检查与提交之间仍可能发生外部变化；如出现网络超时，不应盲目重试，请先重新读取目标记录确认实际结果。

## 从 V1.8.10 升级

```bash
cd /opt/webdav-github-sync
docker compose stop
cp -a app app.v1.8.10.bak
unzip -o /opt/ip-sync-v1.8.11-update.zip -d .
docker compose start
docker compose logs --tail=100
```

刷新网页（Ctrl+F5）。升级包包含完整 app/ 源码，不覆盖 .env、config.yaml、compose.yaml、data/。镜像和依赖不变，无需重新构建。完整安装包包含部署配置和测试。

## 验证范围

原有202项回归测试及新增7项自动化测试全部通过（209项）。JavaScript 语法检查通过。Chromium 模拟 API + 实际后端测试桥验证记录组打开、暂存、改名、新增删除、代理修改、保存、校验失败及取消，390px 移动端弹窗无横向溢出。真实 Cloudflare 写入、Docker 和手机尚未联调。截图为模拟记录，不是实际用户账户数据。

---

# V1.8.10 更新说明（基于 V1.8.9）

## 系统设置：连接组页签

移除独立的「多组连接管理」板块。WebDAV 连接、GitHub 仓库、DNS 托管配置各自仅占一个板块，标题下直接显示组名页签及「＋ 添加」。点击组名切换配置；新增组默认切换到新组。每个组都可以修改组名称，原默认组也可重命名（内部 ID 始终为 `default`）。原有附加连接组自动出现在各自的板块中，无需迁移文件。组名修改及新增连接均通过「保存并应用」保存；切换页签不会丢弃未保存的表单修改。每组独立折叠，保持原有折叠配置键。

- 各组使用独立的认证信息；新组不会继承默认组的密码或 Token。
- 每个 GitHub 组均提供独立保存 Token、手动读取仓库、选择分支、检测连接等完整功能。首次单独保存新组 Token 时，会建立仅含组名称及 Token 的连接组，其他未保存配置不被提交；仓库选择及其他设置仍需点击「保存并应用」。
- 每个 Cloudflare 组保持独立域名、读取范围、记录列表和账户认证；WebDAV 组独立检测连接。
- 默认组不能删除；任何已被任务引用的附加组不能删除。改名只改变显示名称，不改变内部 ID、任务引用、监控基线或历史。每类仍最多支持 50 个附加组。
- 任务管理及 DNS 管理的连接组选择框使用当前组名称。数据存储结构及 DNS/同步算法沿用 V1.8.9。

## 升级 V1.8.9 → V1.8.10

```bash
cd /opt/webdav-github-sync
docker compose stop
cp -a app app.v1.8.9.bak
unzip -o /opt/ip-sync-v1.8.10-update.zip -d .
docker compose start
```

浏览器强制刷新。无需重建镜像、重建容器或新增依赖。升级包仅包含 app/ 全部程序文件，不覆盖 .env、config.yaml、compose.yaml、data/。完整安装包保留部署文件及测试。

## 验证

197 项原有回归测试及新增 5 项测试，共 202 项通过。JavaScript 语法检查通过；Chromium 使用实际前端和本地 API 测试桥验证新增、切换、改名、认证隔离、GitHub Token 保存和仓库选择、Cloudflare 读取、配置保存与重载、任务选择及手机布局。远程 API 使用模拟数据；尚未进行真实 Docker、GitHub、WebDAV 和 Cloudflare 联调。当前页签仅为网页会话状态，重新打开网页默认显示默认组；持久化的是组配置、名称和折叠状态。

---

# V1.8.9 更新说明（基于 V1.8.8）

## DNS 日期优先、同日网速降序

DNS 管理 → 展开任务 → 执行策略：新增「网速列」。读取表格列及国家后可下拉选择实际表头，也可手动填写列号。新任务默认 G（原汇总表的平均速率）；旧任务未指定网速列时仍按同日原行序，选择正确的网速列并保存即可启用新排序。

1. 先按时间周期、国家黑白名单、IP 类型筛选；不读取未来日期。
2. 日期从近到远，同一天网速从高到低（数值比较而不是字符串比较），相同网速维持原表顺序。日期含时分秒时仍按日分组。
3. 全局 IP 去重后按排序顺序截取保留数量；重复 IP 优先最近日期，同日优先最高网速。
4. 不足数量时依次向更早日期补足，不超出时间周期；没有符合条件的 IP 时仍读取实际 DNS 数量并保护原记录。
5. 网速接受数字及 MB/S 后缀（不区分大小写）；不做其他单位转换。空白、非数字、负数及非有限值排在当日有效网速之后，仍可在数量不足时入选。零是有效速度。网速列留空则关闭同日网速排序。
6. 首页及 DNS 管理的预览显示选中 IP 的日期、网速、顺序及无效网速提示。保守/全量上传沿用原规则；筛选顺序决定选中哪些记录，不保证 DNS 查询响应顺序。

### 时间周期兼容

新版页面按实际包含的自然日数量配置：3 天 = 24、25、26 日（今天为 26 日），1 天 = 仅今天。新版配置字段 `window_days: 3`，范围 1~3651。旧 `days` 字段代表向前偏移天数，例如旧 `days: 2` 实际仍覆盖 3 天，新页面显示 3，避免升级改变旧任务筛选范围。编辑时间周期后保存为 `window_days`；如两字段同时存在，以 `window_days` 为准。

```yaml
# DNS 任务执行策略片段
window_days: 3
date_column: A
ip_column: B
country_column: J
speed_column: G
count: 5
```

## 升级 V1.8.8 → V1.8.9

```bash
cd /opt/webdav-github-sync
docker compose stop
cp -a app app.v1.8.8.bak
unzip -o /opt/ip-sync-v1.8.9-update.zip -d .
docker compose start
```

浏览器 Ctrl+F5 刷新，进入 DNS 任务设置网速列并保存，先预览再执行。升级包包含完整 app 目录，不覆盖配置、凭据及 data 目录，不需要重建镜像或增加依赖。

验证：197 项 Python 自动化测试通过（原有 189 项 + 新增 8 项）；JavaScript 语法检查通过。使用实际生成的 XLSX/CSV 和模拟 Cloudflare 接口验证，未在真实 Cloudflare、Docker 及浏览器端到端环境联调。

---

# V1.8.8 更新说明（基于 V1.8.7）

修复 DNS 首页在筛选 IP 数为 0 时「原有记录」「最终记录」显示 — 的问题。旧版在筛选为空时提前退出，没有读取 Cloudflare 目标记录。

- 每次正常完成表格筛选（包括零个 IP）都读取目标账户、托管域名、记录名称和类型对应的现有 DNS 记录，不受系统设置中的浏览筛选条件影响。
- 无记录时保持原有 DNS 不变，筛选/删除/新增均为 0，原有及最终记录均为本次实际读取数量。如果目标本来不存在，则显示 0。保守及全量模式均禁止在空筛选时执行任何 DNS 写入。
- 首页状态、预览、七天历史记录均可获得上述实际数量。历史记录保存无记录原因和读取数量。旧历史不追溯；升级后执行下一轮任务或手动执行，刷新首页统计。
- 全量模式在筛选签名未变化且按既有逻辑跳过重建时，仍会查询真实 DNS 数量；本次无写入所以新增、删除为 0。不改变原有跳过重建规则。若外部修改 DNS，需要手动执行或等后续满足原有全量更新条件时重新同步。
- Cloudflare 查询超时或权限错误时仍记为失败，错误原因进入历史；不将读取失败当作零条记录。首页保留此前已知统计（如果存在）。源文件读取或筛选异常仍走原有异常流程。
- 不改变日期/国家/IP 筛选、保守/全量上传规则、任务关联及调度、历史保留时间、连接配置。

## 升级 V1.8.7 → V1.8.8

```bash
cd /opt/webdav-github-sync
docker compose stop
cp -a app app.v1.8.7.bak
unzip -o /opt/ip-sync-v1.8.8-update.zip -d .
docker compose start
```

浏览器 Ctrl+F5 刷新。升级包包含完整 app 源码，不覆盖 `.env`、`config.yaml`、`compose.yaml`、`data/`。无需重新构建镜像或增加依赖。

验证：189 项 Python 自动化测试通过（184 项原有测试，其中 3 项按新行为调整断言，另新增 5 项）；JavaScript 语法检查通过。Cloudflare API 使用模拟响应，未在真实 Cloudflare、Docker 环境联调，未进行浏览器端到端测试。

---

# V1.8.6 更新说明

基于 V1.8.5 完整源码，保持现有配置、同步逻辑和 DNS 筛选/上传规则。

- DNS 管理状态：筛选不到符合条件的 IP 时显示「无记录」（非失败），不发送 Cloudflare 请求，不删除现有 DNS。筛选数、删除数、新增数显示 0；未读取的原有和最终记录数显示 —，而非误显示 0。旧版保留的相同空结果错误状态在加载时转换为「无记录」。真实网络、文件读取、Cloudflare 等异常仍显示「失败」。
- 首页 DNS 列表在新增记录前增加删除记录列，统计经成功提交及核验的本次删除数量。保守上传统计实际删除的不匹配或重复记录，全量上传统计被重建的旧记录数。失败后的首页保留最近成功统计，历史中的未确认数显示 —。全量模式无变化且跳过读取时保留上次统计。
- DNS 行操作新增历史记录按钮，复用普通任务的历史面板及分页、刷新、单任务清空、二次确认。独立数据库 `data/dns-history.sqlite3`，与普通任务历史隔离，保留最近 168 小时，每页 50 条。记录完成时间、执行方式、状态、筛选 IP 数、原有、删除、新增、最终记录数及目标/详情。记录实际变更、无记录、失败和手动无变化；自动无变化不重复记入。自动与手动来源区分，自动全量刷新不算手动。原先的详细异常移至历史记录；预览仍可显示筛选失败原因。历史从升级后开始记录，不追溯旧版日志。
- 升级包仅覆盖 app 的修改文件及 README.md，保留 .env、config.yaml、data，仍然使用既有 Docker 镜像和依赖。

## 升级 V1.8.5 → V1.8.6

```bash
cd /opt/webdav-github-sync
docker compose stop
cp -a app app.v1.8.5.bak
unzip -o /opt/ip-sync-v1.8.6-update.zip -d .
docker compose start
```

浏览器强制刷新（Ctrl+F5）。179 项自动化测试通过（原 173 项及新增 6 项），JavaScript 语法检查通过。Chromium 内存页面连接本地后端测试桥，验证 DNS 列对齐、无记录状态、历史查询/清空、页签切换及 390px 移动端无页面横向溢出。浏览器直接访问本地 HTTP 服务受环境策略限制，未进行真实 Docker 或 Cloudflare/WebDAV/GitHub 联调。

---

# V1.8.5 更新说明

基于 V1.8.4 完整源码，仅新增任务排序和 DNS 任务标题展示，后端仅更新版本号。

- 任务管理、DNS 管理的任务卡片左侧新增六点拖拽手柄。PC 鼠标或手机触摸拖动，蓝色插入线提示放置位置，靠近屏幕上下边缘时自动滚动。键盘聚焦手柄后可用上下方向键调整。两种任务独立排序。
- 点击「保存并应用」将任务列表顺序保存至原有配置；刷新或重启后恢复。保留任务对象内容、名称、关联任务及折叠设置，不清空历史或重新建立检测基线。排序同时改变配置列表顺序，但不是执行优先级保证。
- DNS 管理任务卡片标题为「任务名称 · 目标 DNS 记录名称 · 国家标签」。单一国家显示该国家，多国家和全部国家显示「随机」；未填白名单显示「未设置」。国家标签提示显示实际白/黑名单。仅为展示名称，不改变筛选算法。
- 升级包仅覆盖 app 下的静态网页及 webui.py 版本号、README.md，不覆盖 config.yaml、.env、data。停止容器、备份 app、解压覆盖、启动即可，无需重构镜像。
- 测试：173 项原有 Python 回归测试全部通过，JS 语法检查通过；Chromium 内存页面模拟 API 验证两种任务的鼠标排序、键盘排序、保存重新加载、DNS 标签、390px 移动端布局及模拟触摸排序。尚未进行真实 Docker/手机/远程服务联调。

---

# V1.8.4 更新说明

- 运行总览的任务状态分为「任务管理状态」和「DNS 管理状态」，右侧管理任务按钮随分组切换；DNS 列表支持执行与只读预览。
- DNS 状态新增筛选 IP 数（去重及保留数量限制后的实际选中数量）、原有记录、新增记录（创建数，全量模式为重建数）、最终记录（核验后的记录总数）。失败时保留最近成功统计；旧状态缺少选中数量时使用已核验的总数。全量模式无变化跳过写入时保留上次实际操作统计。未执行的统计显示 —。
- DNS 基础配置的「已有 DNS 记录组」旁新增读取按钮，直接使用当前选择的 Cloudflare 连接组和已选托管域名，无需在系统设置预先读取记录。支持选择已有 A/AAAA 组与手动填写；读取不会改动 DNS。
- 国家名称改为全部国家/指定国家下拉选项。指定国家可手动填写或从表格勾选；折叠后显示已选国家，再点击箭头展开。折叠状态随配置保存，不改变筛选规则或执行签名。
- 兼容 V1.8.3 任务和持久化数据。升级包仅覆盖 app 及说明，不覆盖 config.yaml、.env 或 data。停止容器，备份 app，解压增量包到项目根目录，再启动容器即可；无需构建镜像。
- 测试：173 项 Python 单元测试通过（原169项+4项），JavaScript 语法检查及 Chromium 模拟 API 交互、390px 移动端检查通过。未连接真实 Cloudflare、WebDAV、GitHub 或 Docker 环境。

---

# IP Sync V1.8.0 · Cloudflare DNS 管理

基于 V1.7.12 完整源码，新增独立 DNS 配置与任务，不改变旧任务标识、状态、数据文件、原有三种同步类型和监控策略。Docker 仍复用现有运行环境，未新增依赖。

## 升级

```bash
cd /opt/webdav-github-sync
docker compose stop
cp -a app app.v1.7.12.bak
unzip -o /opt/ip-sync-v1.8.0-update.zip -d .
docker compose start
```

保留 `.env`、`config.yaml`、`data/`。浏览器强制刷新。完整安装包内的 config.yaml 仅提供新的空 DNS 配置模板；增量包不会覆盖已有 config.yaml。新增 `data/dns-state.json` 保存 DNS 最近执行状态；现有历史记录数据库不变。

## 配置 Cloudflare

1. 系统设置 → DNS 托管配置。填账户 ID（Cloudflare 控制台账户信息中的 32 位 ID）和 API Token，两者默认隐藏，可用眼睛按钮查看。
2. Token 创建：https://dash.cloudflare.com/profile/api-tokens 。权限选择 Zone / Zone / Read、Zone / DNS / Edit，资源范围限制为需操作的域名。API 使用 Cloudflare 官方固定 HTTPS 地址，与 GitHub 中转代理无关。
3. 点击读取域名，勾选一个或多个域名，点击读取 DNS 记录。按名称和类型分组，展示记录值个数和代理状态；混合代理状态注明部分开启。不展示每个 IP。
4. 保存并应用。凭据写入受限权限的配置文件，未加密；通过已认证接口可回显，不包含在导出配置中。建议仅可信局域网或 HTTPS 管理。

## DNS 管理

导航的任务管理后新增 DNS 管理，手机端底栏新增第五个入口。添加 DNS 任务，默认停用，设置名称、托管域名、完整记录名称、A/AAAA 类型、白名单/黑名单、国家列表（逗号、顿号、分号分隔）、保留个数（1~100）、关联任务、保守/全量上传。已有记录组可从读取到的列表选择，也可手填新记录名。代理状态默认继承；新建 DNS-only（不代理）；混合状态必须显式选择。新增记录的 TTL 默认继承一致的 TTL 或自动 TTL。全量重建会失去原记录特有的备注、标签等元数据。

执行策略：本地汇总表格或 WebDAV 表格，手填或浏览路径；时间周期按容器时区（原 Docker TZ=Asia/Shanghai），2 天含今天、昨天、前天。默认日期 A、IP B、国家 J，第一张工作表、从第 2 行读取。支持真实 Excel 日期、yyyy/mm/dd、yyyy-mm-dd 等日期文本。忽略无效日期、未来日期、无效 IP 及不匹配记录类型的 IP。国家名称精确匹配，忽略大小写、首尾空格，不进行国家别名转换。黑名单留空不过滤国家，白名单至少填写一项。按日期降序，同一天按源表行序，IP 去重后取前 N 个；不足 N 时仅保留实际匹配数，不用超期 IP 补足。没有匹配 IP 则拒绝更新以保护原 DNS。

保存后可对停用任务点击“预览筛选与变更”（只读）；确认筛选结果和增删数量后，启用并保存，再手动执行或等待关联任务。关联任务成功同步或正常无变化检查后执行 DNS；基线、空表及失败时不执行。无关联时仅可手动执行。DNS 失败不会改写原任务成功状态，记录在 DNS 任务状态和运行日志中，下一次关联任务成功轮询再次尝试；无关联任务失败需手动重试。DNS 与原任务共用串行工作线程，网络耗时可能延后其他任务。

保守上传：先读取目标名称和类型的全部记录，保留 IP 相同的记录，新增缺失记录，删除不在筛选结果中的旧 IP 和重复项，以满足保留个数。显式更改代理时才修改相同 IP 的代理状态。全量上传：读取旧记录 ID（删除需要），不做 IP 值差异比较，删除该记录组后重建全部筛选结果。手动执行或关联任务实际同步成功时执行全量；关联任务无变化时，仅在选中 IP、日期或有效任务配置变化后全量重建。两种方式均只变更指定 zone、名称、A/AAAA 类型，使用 Cloudflare DNS batch API，提交后重新查询验证记录值和代理状态。单次变更超过 200 项拒绝写入（兼容 Free 套餐限制）。Cloudflare 数据库批处理为事务，但全球 DNS 传播并非原子；不要让其他程序并发管理同一记录组。真实代理开启会改变域名实际解析的客户端可见 IP，如需直接返回优选 IP 请使用 DNS-only。

API 文档：https://developers.cloudflare.com/api/resources/dns/subresources/records/methods/batch/ 。测试：原有131项及新增19项自动化测试、JavaScript 语法检查；Chromium 内存页面模拟配置、域名列表、记录组、文件浏览、预览及390px移动端布局。尚未连接真实 Cloudflare、WebDAV 或 Docker 环境，不保证真实账号权限、记录限制或服务端兼容性。旧 XLS 解析依赖现有 xlrd，当前测试环境未安装 xlrd，未实测该分支。

---

# IP Sync V1.7.12 · 手机首页与页面标题优化

基于 V1.7.11 完整源码，本次仅调整网页显示和版本号，所有同步逻辑、任务配置及数据格式保持不变。

- 手机首页（≤ 680 CSS px）：缩小标题至 22px，隐藏说明性副标题，刷新状态与立即同步全部并排铺满内容宽度（1:1.3），统一为至少 44px 高的触控按钮，保留原有操作及同步确认。
- PC 和手机四个页面统一仅保留中文页面标题，移除 TASKS、SETTINGS、ACTIVITY 等英文装饰标签以及同步流程内的 SYNC PIPELINE 标签；业务名称、字段与技术术语不变。
- 保留白底固定手机底栏、PC 左栏、深色主题及独立的同步流程折叠偏好。更新静态资源版本号以避免浏览器复用旧样式。

## V1.7.11 → V1.7.12

```bash
cd /opt/webdav-github-sync
docker compose stop
cp -a app app.v1.7.11.bak
unzip -o /opt/ip-sync-v1.7.12-update.zip -d .
docker compose start
```

保留 `.env`、`config.yaml`、`data/`，无需重建镜像、重建容器或新增依赖。PC 按 Ctrl+F5，手机重新打开页面。

验证：131 项既有自动化测试全部通过；JavaScript 语法检查通过；Chromium 内存页面和本地 API 测试桥验证了 320、390、577、680px 的首页按钮对齐与触控高度、四页导航、英文标签移除、底栏固定、折叠偏好独立、桌面列对齐及明暗主题。同步确认仅测试取消操作，未实际提交 GitHub 或 WebDAV 文件。未在真实手机、Docker 和远程服务环境联调。

---

# IP Sync V1.7.11 · 移动端底部导航与同步流程折叠

基于 V1.7.10 完整源码，原有同步、配置、统计和历史记录逻辑不变。

- 手机端（视口宽度 ≤ 680 CSS px）隐藏顶部品牌区，四个功能菜单移到底部，白底固定显示，适配安全区并预留内容空间；PC 左侧导航不变。
- 运行总览移除 OVERVIEW 英文标签。同步流程说明可独立展开/收起，手机默认收起，PC 默认展开。两端偏好独立保存于当前浏览器 localStorage，切换尺寸、刷新时自动恢复，不需点击保存并应用，不会修改任务配置或触发同步。清除浏览器站点数据后恢复默认，不跨浏览器同步。
- 明暗主题保留；按需求手机底栏固定白底，其他页面仍随主题切换。

## V1.7.10 → V1.7.11

```bash
cd /opt/webdav-github-sync
docker compose stop
cp -a app app.v1.7.10.bak
unzip -o /opt/ip-sync-v1.7.11-update.zip -d .
docker compose start
```

刷新浏览器（PC Ctrl+F5；手机重新打开网页）。保留 `.env`、`config.yaml`、`data/`。无新增依赖，无需重新构建镜像或重建容器。

测试：原有 131 项自动化测试全部通过，JavaScript 语法检查通过；Chromium 内存页面 + 本地 API 测试桥验证四种手机宽度、四页导航、底栏固定、内容不被遮挡、两端折叠偏好（模拟 localStorage 重新加载）、桌面列对齐、深色主题。真实浏览器直接访问测试站点受环境策略限制，未在真实手机、Docker、WebDAV 或 GitHub 环境联调。

---

# IP Sync V1.7.10 · 状态对齐与系统设置折叠

基于 V1.7.9 完整源码。保留全部同步类型、配置、统计及历史记录。

- 桌面任务状态表头与数据行统一八列宽度，操作列固定为 245px，状态、时间和四项统计居中对齐，不再因某些任务多出下载按钮而错位。窄屏沿用响应式卡片。
- WebDAV 连接、GitHub 仓库、监控策略、高级配置四个系统设置板块独立展开/收起。默认展开，点击保存并应用后将状态存入 `ui_settings_collapsed`，刷新或重启仍保留；折叠仅影响显示，不改变任务内容和监控基线。高级配置的导入、下载和编辑功能在展开后可用。

## V1.7.9 → V1.7.10

```bash
cd /opt/webdav-github-sync
docker compose stop
cp -a app app.v1.7.9.bak
unzip -o /opt/ip-sync-v1.7.10-update.zip -d .
docker compose start
```

浏览器 Ctrl+F5。保留 `.env`、`config.yaml`、`data/`。无新增依赖，无需重新构建镜像或重建容器。

---

# IP Sync V1.7.9 · 文件浏览、代理与历史详情

基于 V1.7.8 完整源码；保留三种任务、独立监控策略、原有配置、IP 统计与七天历史。无新增运行依赖。

## 新功能

- 总览 → 历史记录 → 清空历史：二次确认后仅删除当前任务的历史记录，不删除同步状态、日志或实际文件。后续同步正常记录；七天自动保留规则不变。
- 任务监控策略独立展开/收起，点击保存并应用后记住状态；折叠不影响监控基线。
- 源文件、目标路径旁新增「浏览」，支持根目录、上一级、进入目录及点选文件。源文件从 WebDAV 以 PROPFIND Depth:1 读取，显示 CSV/XLS/XLSX/XLSM；GitHub 目标从当前仓库和分支的 Contents API 读取；WebDAV 及本地汇总目标显示 XLSX。不存在的目标仍手动填写，按原有允许创建目标文件规则执行。浏览本身只读，不触发同步，支持未保存的表单配置。若服务端不支持目录枚举或目录过大，可直接填写路径。单目录最多显示 2000 项；GitHub Contents API 本身最多返回 1000 项。
- 历史详情展示每次重试的阶段、异常名称和处理建议，最终成功或无变化恢复时也保留本轮发生的异常。普通无变化轮询仍不记入历史。每组重试结束时保存一条摘要，若在重试中途退出进程，则尚未结束的尝试不会保存到历史库。旧历史不追溯。不会输出原始 HTTP 响应、URL 中的敏感参数或认证信息。
- 系统设置新增 WebDAV 和 GitHub 请求超时（秒），可按实际网络情况提高至 60 或 90 秒。连接检测及文件浏览仍使用有限的交互超时，独立轮询和失败重试定义不变。

## GitHub 全局代理

系统设置 → GitHub 仓库 → GitHub 代理模式、GitHub 代理地址。预填地址为 `https://gh-proxy.com`，出于 Token 安全考虑默认直连，需主动启用。所有 GitHub API 操作（仓库与分支发现、目录浏览、检测、读取、提交）使用所选代理；WebDAV 不受影响。现有 Token 手动保存、手动读取仓库的操作保持不变。保存并应用后监控任务使用新设置。

- 直连：沿用现有行为。
- URL 中转代理：请求形如 `https://gh-proxy.com/https://api.github.com/repos/...`。此模式会将 GitHub 写权限 Token 和仓库数据交给中转服务，只有信任服务时才启用。公共加速站是否支持认证 PUT、是否限流及是否缓存需自行验证；只读检测通过不表示可写。中转模式必须 HTTPS，禁止自动跨站重定向，提交成功需返回匹配的 GitHub 文件 blob SHA 与 commit 确认；不自动降级直连或切换其他第三方中转。
- HTTP(S) 正向代理：建议使用可信的自建 HTTP CONNECT 代理，如 `http://192.168.1.10:7890`，容器必须能够访问该地址。正常情况下 HTTPS 加密连接在 GitHub 处终止；代理不能解密 TLS（除非额外安装其 CA 等）。无需安装新 Python 依赖。本版不支持带认证的代理地址或 SOCKS 代理。

```yaml
github:
  proxy_mode: "off"  # off / relay / forward；保留现有仓库等其他配置
  proxy_url: "https://gh-proxy.com"
  timeout: 60
```

## 升级 V1.7.8 → V1.7.9

```bash
cd /opt/webdav-github-sync
docker compose stop
cp -a app app.v1.7.8.bak
unzip -o /opt/ip-sync-v1.7.9-update.zip -d .
docker compose start
```

浏览器 Ctrl+F5。增量包不覆盖 `.env`、`config.yaml`、compose.yaml 或 `data/`。不需要重新构建镜像或创建容器。首次安装见下方历史部署说明（使用最新完整包目录）。

## 测试

`PYTHONPATH=app:tests python -m unittest discover -s tests`：129 项通过（115 项回归、14 项新增）。覆盖代理路由与中转提交确认、WebDAV 中文目录及路径限制、GitHub 分支目录、本地文件浏览、历史清空与鉴权、折叠状态键兼容、超时与重试记录。`node --check app/static/ui.js` 通过。Chromium 访问本地服务被测试环境策略阻止，未完成浏览器端到端验证；未联调真实 Docker、WebDAV、GitHub 或 gh-proxy.com 的写入能力。

---

# IP Sync V1.7.8 · 任务独立监控策略

基于 V1.7.7 完整源码，保留 GitHub TXT、WebDAV XLSX、本地 XLSX 三种任务及原有网页、IP 统计、日志、七天历史记录。没有新增运行依赖，继续使用原 Docker 镜像。

## 本次新增

任务管理中，每个任务的基础配置和输出列组合之间新增「任务监控策略」。可以分别设置轮询间隔、失败重试次数（含首次尝试）、重试间隔及首次运行行为。数值留空、首次运行选「继承全局」即使用系统设置中的监控策略。点击「全部继承」清除任务所有覆盖值；保存并应用后生效。总览新增实际轮询间隔、预计下次执行时间及等待重试状态。

可选 YAML / 高级 JSON 配置（以下示例只展示某个已有任务新增的字段）：

```yaml
monitor:                   # 位于 tasks 列表中对应任务内部
  interval: 300            # 秒，最小 5
  retry_count: 5           # 每轮最多尝试 5 次，包含首次；1 表示失败后不重试
  retry_interval: 15       # 秒，最小 1；连续重试间隔为 15、30、45、60 秒
  process_on_start: false  # true 首次立即同步；false 首次仅建立源文件基线
```

各字段独立继承：例如仅指定 `interval: 300`，其他三项随全局设置。删除任务的 `monitor` 配置（或设置 `{}`）全部继承。不需要给现有任务添加字段；旧配置及状态键保持兼容，改变策略不会清空历史、统计、文件哈希或强制重新同步。网页导入和导出配置同样包含任务策略。

## 调度行为

- 每个任务独立维护下一次执行期限。一次同步或最终失败完成后，按自己的轮询间隔计算下一次执行时间。首次加载/新启用任务先检查一次源文件，只有无历史基线时才由首次运行策略决定是否写目标；容器重启不会清空已保存的基线。
- 失败后按任务自己的重试次数和递增间隔调度。等待重试期间，其他到期任务可正常执行；一组已经开始的重试继续沿用该组的重试次数和间隔，新配置对下一组生效。任务处于等待重试时总览会显示错误原因和下次预计时间。历史只记录最终结果；原来的 WebDAV 手动同步遇 423 在下一轮继续强制尝试的规则仍保留。
- 手动同步立即进入队列并绕过文件变化和首次运行限制，优先执行，结束后重新计算该任务轮询期限。其他未到期任务不被强制执行。手动触发同一正在等待重试的任务会开始一组新的尝试。
- 为保护共享状态文件及各目标文件，所有网络和表格处理仍使用单线程串行执行。某个任务真正执行较长时间（如网络超时或大表格处理），其他任务实际开始时间可能延后，但不会因另一个任务的轮询间隔或重试等待而被阻塞。预计时间并非硬实时保证。
- 保存策略后自动唤醒并重新计算正常任务的下一次执行期限；已在执行的轮次不会中途打断。进程重启后重新计算调度，文件基线、统计和七天历史仍持久化。

## V1.7.7 → V1.7.8 增量升级

```bash
cd /opt/webdav-github-sync
docker compose stop
cp -a app app.v1.7.7.bak
unzip -o /opt/ip-sync-v1.7.8-update.zip -d .
docker compose start
```

浏览器 Ctrl+F5 强制刷新。增量包更新 app 源码、测试及本说明，不覆盖现有 `.env`、`config.yaml`、compose.yaml 或 data 目录。无需构建镜像或重建容器。

## 测试

`PYTHONPATH=app python -m unittest discover -s tests -q`：115 项通过（106 项原回归，其中两项调度测试改为虚拟时钟驱动；9 项新增测试）。包含独立轮询、失败重试不阻塞其他任务、部分继承、全局与任务策略覆盖、三种任务首次运行行为、状态键兼容、保存及导入。`node --check app/static/ui.js` 通过。尚未在真实 Docker、WebDAV、GitHub 或浏览器端到端环境联调。

---

# IP Sync V1.7.7 · 本地 XLSX 汇总

基于 V1.7.6 完整源码，新增第三种任务 `local_table`。原有 GitHub TXT 与 WebDAV XLSX 任务不变，旧任务键保持兼容；继续使用现有 Docker 镜像与依赖。

## V1.7.7 本地表格用法

1. 任务管理 → 添加任务 → 同步类型 → 同步到本地表格。
2. WebDAV 源文件路径填写原测速表格，例如 `/测速结果/Cloudflare.csv`。
3. 本地汇总路径填写 `历史IP.xlsx` 或 `测速/历史IP.xlsx`（相对于 `data/local-tables/`，不要填绝对路径）。首次创建请勾选允许创建目标文件。选择源与目标工作表、起始行，选择复制全部数据或自定义输出列。
4. 测试文件，核对真实数据预览，启用任务并保存应用。运行总览可手动同步；同步后点击「下载表格」获取完整去重后的 XLSX（预览仍是最新提取批次）。

- 容器路径 `/data/local-tables/历史IP.xlsx`，宿主机路径 `./data/local-tables/历史IP.xlsx`。沿用原 compose 的 `./data:/data` 挂载，子目录自动创建。删除任务不删除汇总文件。
- 每次源数据变化时读取已有 XLSX、追加当日数据、全局 IP 去重保留最后一条，日期列 A 使用真实日期与 `yyyy"/"mm"/"dd` 格式，IP 列 B，全部数据居中。保留数值类型、其他工作表、筛选；沿用旧版表头校验与公式、保护、合并单元格限制。四项统计及七天历史同样支持。
- 源文件仍通过 WebDAV 获取，支持 CSV/XLS/XLSX/XLSM；目标固定 XLSX。无需 GitHub Token，也不调用 WebDAV 目标文件 PUT/LOCK/UNLOCK。源端网络或读取错误仍可能发生。
- 使用同目录临时文件、fsync 和原子替换写入，失败时保留旧表格（替换后磁盘同步失败时状态可能未记录）。本地模式仅本程序写入，避免在宿主机同时编辑保存目标文件；写入前比较内容，不能保证抵抗其他程序在极短的检查与替换间隔内修改。目标路径限制在 local-tables 内，不允许符号链接或上级目录。大小上限沿用 webdav.max_download_mb（默认 30 MiB），磁盘空间与权限仍需正常。
- 如要迁移远程汇总历史，先下载现有 WebDAV XLSX，放在对应 `data/local-tables/` 路径，确保容器 UID 10001 有权读取并写入目录。新建本地任务，使用相同输出列和目标工作表；停用不再需要的远程汇总任务。不会自动搬迁远程历史。新任务按原监控首次运行策略同步，需立即处理时手动同步。若手动删除目标且源文件没变化，需要手动同步才能重建。
- 网页下载仅允许已认证管理员按启用的本地任务名称下载对应工作簿；不支持任意文件路径下载。无需开放新端口。

### V1.7.6 → V1.7.7 增量升级

```bash
cd /opt/webdav-github-sync
docker compose stop
cp -a app app.v1.7.6.bak
unzip -o /opt/ip-sync-v1.7.7-update.zip -d .
docker compose start
```

Ctrl+F5 刷新。仅更新源码及说明，不覆盖原配置、认证信息和数据，不需要重构镜像或安装依赖。98 项原回归测试及 8 项新增测试全部通过（含真实本地 XLSX 和认证 HTTP 下载接口测试），JS 语法检查通过。未运行真实 Docker，也未进行真实 WebDAV/GitHub 或浏览器端到端联调。

---

# IP Sync V1.7.6 · WebDAV 423 写锁恢复

基于 V1.7.5 完整安装包修复。原有 GitHub 文本同步、WebDAV Excel 汇总、412 兼容上传、斜杠日期、四项统计及七天历史全部保留；Docker 镜像、依赖、配置和任务键不变。

## V1.7.6 更新：HTTP 423 Locked

- 目标已有文件的普通 PUT 返回 423 时，自动尝试 RFC 4918 独占写锁 `LOCK`，仅锁定目标文件（Depth: 0），请求有效期 120 秒（服务器可调整）。申请时带 `If-Match: *`，不主动对目录或不存在的路径申请锁。
- 获得有效的本次锁令牌后，重新下载最新工作簿、合并及去重，使用 `If: (<lock-token>)` 及可用的强 ETag 上传；上传后读取核对文件内容。成功或异常退出均在 finally 中尝试 UNLOCK，仅释放本次成功申请的锁。释放失败记日志，不把已校验成功的写入重新记作失败。程序被强制杀死或网络中断时，锁需由服务端超时清理。
- 兼容上传仍须明确开启，持锁兼容重试可去除 ETag 条件，但永远保留锁令牌条件；不通过删除目标文件、改名或借用其他客户端的锁令牌绕过真实锁定。若服务器拒绝申请锁、文件/目录确实被锁定、读取返回 423 或持锁上传仍拒绝，保留失败原因，按原监控设置继续重试，不记录成功状态。
- 手动同步遇到锁定且重试耗尽时，在进程内保留该任务的手动请求，下一正常监控轮次继续尝试（不立即无限循环）；容器重启不保留该内存请求。自动任务源内容未成功提交时，仍会在后续轮次重新读取最新源文件。没有逐次源文件快照队列。
- 无需修改任务配置。服务端永久内部锁（例如存储后端锁数据库异常）、他人编辑锁、父目录锁或不支持 LOCK/UNLOCK 的实现无法由客户端保证解除；持续失败时需核对服务端日志、关闭编辑程序或由服务端管理员处理锁。不得在多写入者环境启用无条件兼容上传作为绕锁手段。
- 98 项自动化测试通过（85 项原回归及 13 项新增测试）；JavaScript 语法检查通过。使用模拟 WebDAV 响应验证协议及失败路径，未连接真实 WebDAV 或实际运行 Docker；尚不能确认用户服务器返回 423 的根因。

### V1.7.5 → V1.7.6 增量升级

```bash
cd /opt/webdav-github-sync
docker compose stop
cp -a app app.v1.7.5.bak
unzip -o /opt/ip-sync-v1.7.6-update.zip -d .
docker compose start
docker compose logs --tail=100
```

浏览器 Ctrl+F5 刷新，运行总览手动同步汇总任务。增量包只覆盖三个源码文件与 README，不覆盖 `.env`、`config.yaml`、`data/` 或 Compose。无需构建镜像、重建容器或安装依赖。

## V1.7.5 更新

- 运行总览「任务状态」增加「本地提取」「去重」两列。两种任务共用统计规则：本地提取 = 本次源表格 A 列非空输出记录数（含重复及非标准 IP）；去重 = 本次合并旧目标文件与新记录时删除的重复合法 IP 行数（包括源文件内部重复、与旧目标重复及旧目标内部重复，不计空行）。新增 IP 数 = 合并后新增的唯一合法 IP 数；总 IP 数 = 合并后的合法唯一 IP 总数。
- 总览保留最近一次成功同步的四项统计，普通无变化轮询、空表和失败不覆盖成功统计。升级前无法追溯的提取/去重数显示 `—`，下一次成功同步后更新；状态仍存储在 `data/state.json`，无需重置。
- 每个任务的「预览」右侧新增「历史记录」，独立历史面板显示完成时间、自动/手动、结果、四项统计、目标文件、错误原因。按完成时间倒序，每页 50 条，支持翻页和刷新；历史仅存执行统计摘要，不保存每次源文件或完整文本快照。
- 成功同步（即使最终文本无需 Commit）、首次基线、空表及最终失败各记录一次；重试过程不单独计数，普通无变化轮询不记入。失败时已完成的提取可显示，未确认的去重/新增/总数显示 `—`。基线和空表只记录实际提取数。历史按任务名称查询，改名后旧名称的记录不随之迁移；更换目标但名称不变时可在目标字段区分。
- 独立 SQLite 文件 `data/history.sqlite3`，使用 Python 标准库，无需新增依赖。保留最近连续 168 小时，程序每个监控轮次及历史查询时删除过期记录；容器停止期间不运行清理，恢复后自动清理。重启不丢失未过期历史；清空运行日志不会清空历史。历史从升级后开始记录，不从旧日志推测历史。历史保存失败只记日志，不重复执行已成功的远程写入。
- 85 项自动化测试通过（原 79 项含更新统计断言，新增 6 项）；JavaScript 语法检查通过。真实 Docker、WebDAV 和 GitHub 未联调；当前测试环境 Chromium 禁止访问本地测试地址，未完成浏览器端到端测试。

### V1.7.4 → V1.7.5 增量升级

```bash
cd /opt/webdav-github-sync
docker compose stop
cp -a app app.v1.7.4.bak
unzip -o /opt/ip-sync-v1.7.5-update.zip -d .
docker compose start
```

浏览器 Ctrl+F5 刷新。无需构建镜像、重建容器或安装依赖。增量包只包含 `app/` 与 README，不覆盖 `.env`、`config.yaml`、`data/` 或 Compose。新数据库自动在现有可写的 data 目录生成。

## V1.7.4 更新：HTTP 412 兼容上传、日期格式

基于 V1.7.3 原始完整包修改；保留现有配置、任务、运行状态和 GitHub 同步逻辑。

- HTTP 412 表示服务器拒绝上传前置条件。旧版上传使用 `If-Match`（目标已存在）或 `If-None-Match: *`（创建目标），服务器可能因真实并发更新、ETag 不匹配或条件请求实现不兼容而拒绝。
- 汇总目标 GET 请求禁用缓存并请求 identity 编码，避免缓存/压缩造成 ETag 差异。收到 412 后重新读取并比对完整文件字节；真实变动时停止本次上传，由原有重试机制重新合并；内容相同但强 ETag 变化时优先用新的 ETag 重新尝试。
- 原有 `allow_unsafe_put` 选项保持兼容，网页改名「WebDAV 兼容上传（仅单写入者）」。若服务器仍返回 412 或未提供强 ETag，在确认只有本程序写入汇总文件后，可在该任务中启用选项，保存并手动同步。程序在去除条件头前再读取校验目标文件未变化，上传后重新下载核对字节一致才记录成功。新文件创建亦适用，但必须已允许创建且多次读取仍为 404。若目标在读取过程中被修改或被创建，绝不直接覆盖；再次轮询重新合并。默认关闭兼容模式，不主动降低并发保护。兼容模式仍存在最后一次读取与写入之间的竞争窗口，不适用于多写入者；服务端若不遵守缓存指令，也可能影响校验。HTTP 423 文件锁不会被绕过。若兼容 PUT 仍失败，需检查服务器写权限、锁或服务端日志。
- 日期仍以真实 Excel 日期类型保存；使用带字面斜杠的 Excel 自定义格式 `yyyy"/"mm"/"dd`，强制显示 `2026/11/26`。已有日期类型及可识别的 `yyyy-mm-dd`、`yyyy/mm/dd` 日期文本在下次成功合并时统一格式，保留原日期。网页样本预览、本地 TSV 也统一为 `YYYY/MM/DD`。现有文件在下一次同步前不会被主动改写；需要立即更新请手动同步该任务，当前源表内 IP 的日期仍按原规则更新为本次日期。
- 本地 79 项自动化测试通过（原有 68 项测试按新行为调整断言及模拟数据，新增 11 项），JavaScript 语法检查通过。未使用真实 WebDAV 服务器联调或构建 Docker 容器，无法保证所有服务端兼容实现均能写入。

### V1.7.3 → V1.7.4 增量升级

```bash
cd /opt/webdav-github-sync
docker compose stop
cp -a app app.v1.7.3.bak
unzip -o /opt/ip-sync-v1.7.4-update.zip -d .
docker compose start
```

浏览器 Ctrl+F5。无需重构镜像、无需新增依赖。升级包不覆盖 `.env`、`config.yaml`、`data/` 或 Compose 配置。若仍报 412 且确认没有其他写入者，请打开任务管理，在汇总任务基础配置中勾选「WebDAV 兼容上传（仅单写入者）」，保存并手动同步。

## V1.7.3 新增：WebDAV Excel 汇总任务

- 任务管理 → 添加任务 → 同步类型，选择「同步到 WebDAV 表格」。旧任务没有 `sync_type` 字段时依然按 GitHub TXT 方式执行，旧任务状态指纹兼容，不会因版本升级重新同步。
- 源文件仍支持 CSV、XLS、XLSX、XLSM；**汇总目标为 XLSX**，使用系统设置中的同一个 WebDAV 根地址与凭据。两个路径均相对于该根地址，目标父目录应事先存在。不要将源和目标设为同一文件。
- 源工作表与目标工作表可以分别选择编号（0 为第一张）或名称。目标工作表第一行是表头，A 列为日期，B 列为 IP，剩余列与输出列对应；现有目标工作表的表头必须与本次输出完全匹配，否则拒绝覆盖。勾选允许创建目标文件时，可以自动创建新 XLSX 和第一张/指定名称的工作表，并生成表头；现有空白工作表也可以初始化。已存在的工作簿中，指定工作表必须存在。
- 输出列组合提供「复制全部数据（整行）」和「自定义输出列组合」。整行模式跳过源表头，读取 A 非空的数据行，按原始列顺序复制单元格值并保留空列；自定义模式固定日期与 IP 在前两列，按配置顺序将其它列放在独立单元格，空值保留空单元格，支持前后缀及小数位数。不再使用 TXT 的 # 和字段分隔符。无前后缀的数值仍以数值保存，CSV 明确的数值字符串转换为数值；整行模式不复制源表格式或公式，仅复制值（Excel 公式使用已有缓存值）。
- 新行日期使用容器当次同步的本地日期（默认 Asia/Shanghai），存储为真实 Excel 日期，显示 `yyyy/mm/dd`。原有未被替换的 IP 保留原日期。全表按 B 列的合法 IPv4/IPv6 逆序去重，保留最后出现的行，新批次中的重复 IP 也保留最后一次。保留非标准 IP 行，但不计入唯一 IP 统计（沿用 GitHub 规则）。最终旧的未重复记录在前，新记录在后。目标工作表的表头及所有保留数据居中，自动筛选范围更新；不修改其他工作表的单元格内容。
- 对已有目标工作表的合并单元格、保护状态、数据区公式、超出表头的额外数据或不兼容 Excel 表对象，拒绝写入以防破坏复杂工作簿。建议使用专门的普通汇总数据工作表，避免依赖行号的复杂公式、外部引用、图形或高级 Excel 对象；openpyxl 不保证保留所有高级 Excel 特性。
- 与原任务共用变动检测、失败重试、首次启动策略、总览新增 IP/总 IP 数、状态持久化、日志。源文件有效内容未变化时不更新日期；强制同步可以重新处理。表格任务不需要 GitHub Token，GitHub 认证失败也不阻止其他已配置有效的表格任务执行。新增 IP 数与总 IP 数只计算唯一合法 IP。
- 文件测试和实时预览：测试源文件，查看原始表头和前 5 条真实样本；下方显示带日期的实际输出单元格布局。切换全部数据/自定义列和修改小数位等会刷新预览，不上传目标文件。总览预览显示本地最近一次提取批次的 TSV，不是远程合并全表。
- 默认使用强 ETag / If-Match（新文件 If-None-Match: *）上传；服务端需要支持且遵守 HTTP 条件请求。发生冲突会重新下载后重试。若服务端没有强 ETag，默认停止写入；确认没有其他程序或人员同时修改时，可勾选「无强 ETag 时允许写入」：程序上传前再次读取并比对文件，但无法彻底消除并发覆盖风险。WebDAV GET/PUT 权限必须具备，读取检测不是写权限证明。
- 目标下载、上传大小上限沿用 `webdav.max_download_mb`（默认 30 MiB），达到 Excel 行/列上限时拒绝上传。由于 Excel 是压缩工作簿，每次需要下载、合并、上传整个目标文件，不是远程单元格增量编辑。

### 网页配置示例

新建任务 → 同步到 WebDAV 表格 → 源文件 `/测速结果/Cloudflare.csv` → 目标 `/测速汇总/历史IP.xlsx` → 源/目标工作表 0 → 起始行 2 → 复制全部数据 → 允许创建目标文件（首次目标不存在时）→ 测试文件 → 启用任务 → 保存并应用。旧 GitHub 任务无需修改。

同一任务的 YAML 示例（添加至现有 `tasks`，不要替换原任务）：

```yaml
  - name: "测速历史汇总"
    enabled: true
    sync_type: webdav_table
    source: "/测速结果/Cloudflare.csv"
    target: "/测速汇总/历史IP.xlsx"
    sheet: 0
    target_sheet: 0
    start_row: 2
    table_mode: all
    csv_encoding: utf-8-sig
    csv_delimiter: ","
    keep: last
    remove_empty_lines: true
    create_if_missing: true
    allow_unsafe_put: false
```

若需要自定义列，将 `table_mode` 改为 `custom` 并添加例如：

```yaml
    output_fields:
      - column: H
      - column: F
        decimals: 2
      - column: E
        decimals: 2
```

示例目标列：日期、IP 地址、地区码、平均速率、TCP 延迟。日期和 IP 自动添加，不需要配置 A 列。数值列如需参与筛选统计，建议不要添加单位后缀（单位可由源表头注明）。不同列布局请使用不同目标文件；不要把不同结构的表格写进同一个目标。

### V1.7.2 → V1.7.3 增量升级

```bash
cd /opt/webdav-github-sync
docker compose stop
cp -a app app.v1.7.2.bak
unzip -o /opt/ip-sync-v1.7.3-update.zip -d .
docker compose start
docker compose logs --tail=100
```

浏览器 Ctrl+F5。升级包仅含应用文件、说明和新增测试，原 `.env`、`config.yaml`、`data/`、Docker 镜像全部保留，不需要重新构建镜像。首次部署完整包仍按下方原有首次安装说明操作。

### V1.7.3 测试

本地 68 项 Python 自动化测试通过（55 项原有回归 + 13 项新测试），JavaScript 语法检查通过。新测试覆盖 CSV/XLSX 源、全行/自定义列、日期、居中、全局去重、空字段、保留其他工作表、筛选范围、数值格式、真实样本、目标创建、冲突重试、无 ETag 保护及旧任务兼容。WebDAV HTTP 响应采用模拟接口。未完成新版浏览器端到端、真实 WebDAV/GitHub 或 Docker 联调。XLS/XLSM 继续沿用原有源解析器，未实测这两种格式；测试环境缺少 xlrd，但原 Docker 依赖仍包含它。

## V1.7.2 更新（基于 V1.7.1 实际源码）

1. 每个任务、每个输出列组合区域均可独立展开或收起。点击「保存并应用」后，状态保存在任务的 `ui_collapsed` / `ui_columns_collapsed` 字段，刷新页面、重启容器后仍生效。两个字段不参与任务同步指纹，单纯折叠不会导致重新同步。
2. GitHub Token 不再自动发现仓库：输入 Token，点击「保存 Token」单独持久化（不保存其他未提交的表单修改、不立即读取仓库），再手动点击「读取仓库」。选定仓库后读取分支；切换设置页面及刷新页面均不自动发现仓库。仓库与分支的更改仍需点击全局「保存并应用」。
3. WebDAV 账号直接显示，密码及 GitHub Token 默认遮挡，点击眼睛图标可查看/隐藏已保存值；留空保留旧值。网页保存的凭据优先于 .env。只有通过后台认证和请求来源校验的凭据接口可以获取明文；普通配置接口、下载配置、高级 JSON 和日志不包含这些字段。凭据仍以明文保存至权限 0600 的网页配置文件，请仅在可信内网或 HTTPS 下使用。
4. 高级配置新增「导入配置」：选择通过「下载配置」生成的 JSON（最大 480 KiB），服务器校验后导入表单，核对后点击「保存并应用」才会生效。保留现有认证信息，不导入或导出密码、Token；未增加 YAML 文件导入。
5. 运行总览任务列表新增「新增 IP 数」「总 IP 数」：新增数为本次成功同步前后合法 IPv4/IPv6 唯一集合的差集，旧 IP 更新备注不计新增；总数为最终去重后的合法 IP 数。失败不更新统计，无变化的常规轮询保留上次成功同步的统计，手动同步若无新增则记录 0。统计随 state.json 持久化；升级后旧状态缺少统计时，在任务成功轮询时只读目标文件补齐总数，历史新增数未知，显示 — 直到下一次实际同步。总数不是对 GitHub 外部修改的实时监控；外部修改后可手动同步刷新。若提交成功但响应丢失，重试可能把新增记录为 0，仍以实际远端内容去重为准。

### V1.7.1 → V1.7.2 增量升级

```bash
cd /opt/webdav-github-sync
docker compose stop
cp -a app app.v1.7.1.bak
unzip -o /opt/ip-sync-v1.7.2-update.zip -d .
docker compose start
docker compose logs --tail=100
```

浏览器 Ctrl+F5 刷新。保留原有 `.env`、`config.yaml`、`data/` 和 Docker 镜像。升级包仅覆盖应用代码、前端资源、说明及新增测试，不修改部署配置和依赖。

## V1.7.1 更新

- GitHub Token 未配置、格式不正确、已过期、无权限或网络异常时，直接提示原因与处理办法，不再显示 UnicodeEncodeError 等内部异常。Token 首尾空白自动去除，非 ASCII 字符及内部空格在请求前拦截。
- 运行日志页面新增「清空日志」，二次确认后删除当前 monitor.log 的内容和 monitor.log.1、.2 等历史轮转日志。监控继续运行，新日志会正常写入；不删除配置、状态或转换结果。Docker 自身的 stdout/json-file 日志不在清理范围内。
- 清理接口需要后台登录、请求来源校验及显式确认。

从 V1.7 升级（无需构建镜像或重建容器）：

```bash
cd /opt/webdav-github-sync
docker compose stop
cp -a app app.v1.7.bak
unzip -o /opt/ip-sync-v1.7.1-update.zip -d .
docker compose start
```

刷新浏览器（Ctrl+F5）。保留 `.env`、`config.yaml` 和 `data/`。本次 46 项本地自动化测试通过，JavaScript 语法检查通过；未使用真实 GitHub/WebDAV 或 Docker 环境进行联调，未进行新版浏览器交互测试。

## V1.7 测试源文件与实时预览

在「任务管理」中填写 WebDAV 文件路径、工作表、起始行及 CSV 解析参数，点击「删除空行」同行最右侧的 **测试文件**。无需保存配置或启用任务，使用系统设置中正在编辑的 WebDAV 地址和认证信息读取文件。测试不写入 GitHub、不启动同步、不改变监控状态。

- 读取成功后显示文件大小、表格列数、A 列非空记录总数及合法 IP 总数，并展示起始行上一行的表头、前 5 条 A 列非空记录及原始行号。表格最多展示前 64 列；组合预览仍支持样本中其他 Excel 列（A 至 XFD）。
- 输出列组合下方的格式预览使用真实样本，修改列名、顺序、前后缀、小数位或字段分隔符自动刷新，后端与实际同步共用格式化函数（包含 ROUND_HALF_UP 舍入、空字段跳过及数值 0 保留）。只格式化样本，不重复下载 WebDAV 文件。
- 读取地址、认证、工作表、起始行、CSV 编码或分隔符改变后，旧样本失效，需要重新测试。点击保存或重新加载配置后，样本也需重新读取。样本仅存于当前浏览器内存，不持久化。若样本总大小超过 240 KiB，将提示无法预览；下载大小限制仍由原 WebDAV 配置控制。
- 预览仅验证前 5 条非空 A 列的组合格式，不代表所有行转换都成功，也不验证 GitHub 写权限。非标准 IP 仍沿用旧规则保留并提示。Excel 公式使用表格中的缓存值，不重新计算。

### 从 V1.6 升级（无需重新构建镜像）

```bash
cd /opt/webdav-github-sync
docker compose stop
cp -a app app.v1.6.bak
unzip -o /opt/ip-sync-v1.7-update.zip -d .
docker compose start
```

浏览器 Ctrl+F5 强制刷新即可。升级包包含 `app/main.py`、`app/webui.py` 和三个静态前端文件；保留 `.env`、`config.yaml`、`data/`。无新增依赖，不需要重建容器或镜像。

## V1.5.1 网页认证与连接检测

- 在「系统设置」填写 WebDAV 账号、密码及 GitHub Token，点击各自的「检测连接」，无需先保存。
- WebDAV：只读 PROPFIND 检查根目录，GET 检查已启用任务的源文件是否可读取；部分服务不允许目录查询，此时源文件读取成功可视为连通（带提示）。检测不转换或上传文件。
- GitHub：只读检查仓库、分支及启用任务的目标文件。允许创建的缺失文件会提示。检测不创建 Commit；读取成功不能证明 Token 可以写入，仍需 Contents: Read and write 与目标分支的写入权限。
- 点击「保存并应用」后凭据随配置原子保存至 `data/web-config.yaml`（Linux 文件权限 0600，**明文而非加密**），优先使用网页配置；未设置的字段沿用 .env。输入留空保留已保存值，输入新值即可覆盖。网页不再提供匿名访问、恢复 .env 操作，也不显示凭据来源；保留旧版环境变量兼容机制。检测不会保存配置或触发同步。
- 从 V1.7.2 起，已登录的管理员可以通过眼睛按钮查看凭据；普通配置 API、配置下载和高级 JSON 不包含这些凭据；请保护 data 目录及其备份。网页访问推荐 SSH 隧道或 HTTPS；不要直接暴露 HTTP 管理端到公网。

## V1.6 GitHub 自动发现

从 V1.7.2 起，先保存 Token，再点击「读取仓库」手动查询 GitHub 登录账号及 API 返回的可访问仓库（支持分页）。选择仓库后自动填写所属账号并读取分支，默认建议该仓库的默认分支，可以自行更改。打开设置时不会自动查询。查询不会保存配置或写入 GitHub，点击保存并应用后才生效。仓库列表不是写入权限证明；如未返回目标仓库，可检查授权或使用「手动填写」。

创建 Token：https://github.com/settings/personal-access-tokens/new

授权教程：https://docs.github.com/zh/authentication/keeping-your-account-and-data-secure/managing-your-personal-access-tokens

推荐 Fine-grained Token，选择目标仓库，Contents 设为 Read and write。现有所有任务共用全局仓库和分支；切换后请核对每个任务的目标文件路径。

### 从 V1.5 / V1.5.1 升级（无需重建镜像）

```bash
cd /opt/webdav-github-sync
docker compose stop
cp -a app app.v1.5.1.bak
unzip -o /opt/ip-sync-v1.6-update.zip -d .
docker compose start
```

浏览器 Ctrl+F5 刷新。保留原 `.env`、`config.yaml`、`data/`。升级包包含 webui.py 和三个前端文件。无新增依赖，复用已有容器及镜像。

## 首次安装

```bash
cd /opt
unzip webdav-github-sync-v1.7.1.zip
cd webdav-github-sync-v1.7.1
cp .env.example .env
chmod 600 .env
nano .env
nano config.yaml
mkdir -p data
sudo chown -R 10001:10001 data
docker compose up -d --build
docker compose logs -f --tail=100
```

`.env` 示例（用真实凭据替换，后台密码至少 12 字符）：

```dotenv
WEBDAV_USERNAME='WebDAV账号'
WEBDAV_PASSWORD='WebDAV密码'
GITHUB_TOKEN='github_pat_实际令牌'
WEBUI_USERNAME=admin
WEBUI_PASSWORD='替换为独立随机强密码'
WEBUI_BIND=127.0.0.1
WEBUI_PORT=8080
```

GitHub fine-grained token 需指定目标仓库并授予 Contents: Read and write 权限。WebDAV 和 GitHub 凭据可以先留空，登录网页后设置并检测；后台登录密码仍必须在 .env 设置。匿名 WebDAV 可将两个 WebDAV 凭据同时留空。不要把真实 `.env`、data 或日志提交至 GitHub。WebUI 密码必须设置，否则新版拒绝启动。

## 访问管理后台

默认只绑定服务器回环地址 `127.0.0.1:8080`；浏览器通过 HTTP Basic Auth 登录。远程管理推荐从本机执行 SSH 隧道：

```bash
ssh -N -L 8080:127.0.0.1:8080 用户名@服务器IP
```

然后访问本机 `http://127.0.0.1:8080`，输入后台账号及密码。若本地端口冲突，可将 SSH 命令的第一个 8080 改成其他端口。

如需局域网访问，修改 `.env` 的 `WEBUI_BIND` 为服务器局域网地址（或 `0.0.0.0`），然后 `docker compose up -d --no-build --force-recreate`。必须使用防火墙限制管理端来源，建议经 HTTPS 反向代理访问；直接 HTTP 会明文传输认证信息。不要把此内置 HTTP 管理服务直接暴露公网。默认没有 TLS、登录限速或多用户权限系统。

## 网页功能

- 运行状态、任务最近执行时间和错误；每 5 秒刷新状态与日志。
- 手动强制同步单个任务或全部启用任务；即使源文件未变也会重新处理，并按最新 GitHub SHA 合并去重；若结果不变不提交。
- WebDAV 根地址、GitHub 仓库/分支、轮询间隔、重试规则。
- 添加、删除、启用、停用监控任务；不删除 GitHub 历史文件。
- 自定义任意输出列，设置前后缀、小数位，向上/向下调整顺序。
- 预览最近一次本地提取批次（最多 64 KiB），不是 GitHub 全量去重后文件。
- 高级 JSON 编辑与导出（JSON 可作为 YAML 配置读取），保存时校验，拒绝非法配置和并发覆盖。

网页保存配置后立即唤醒监控线程，在当前轮次结束后应用新配置。正在执行的轮次不会中断；手动任务在同一个线程串行执行，不会与自动任务并发写入。全部任务停用后后台仍可访问。

## 配置优先级及备份

首次启动使用项目根目录的 `config.yaml`。网页首次保存后，在 `data/web-config.yaml` 持久化配置，之后优先使用它。根目录的 `config.yaml` 不会被网页修改。网页保存不保留 YAML 注释，但保留配置数据和停用任务。日志级别及滚动配置在进程启动时读取，修改这些高级配置后需重启。

如要恢复根配置：

```bash
docker compose stop
mv data/web-config.yaml data/web-config.yaml.bak
docker compose up -d --no-build --force-recreate
```

保留 `.env`、`config.yaml`、整个 `data/`（包含 `state.json`、`web-config.yaml`、`logs/` 和 `output/`）。若通过网页改动列组合、文件路径等，任务键会变化，按新任务基线规则处理。默认首次立即同步。目标文件不存在时默认禁止创建，超过 1,000,000 字节时拒绝写入。

## 已部署 V1.2 的升级（无需构建镜像）

假设旧项目在 `/opt/webdav-github-sync`，新版在 `/opt/webdav-github-sync-v1.6`：

```bash
cd /opt/webdav-github-sync
docker image inspect webdav-github-sync:1.1
docker compose stop
cp -a app app.v1.2.bak
cp compose.yaml compose.yaml.v1.2.bak
cp -a /opt/webdav-github-sync-v1.6/app/. app/
cp /opt/webdav-github-sync-v1.6/compose.yaml .
cp /opt/webdav-github-sync-v1.6/Dockerfile .
cp /opt/webdav-github-sync-v1.6/.dockerignore .
nano .env
# 在现有 .env 末尾增加 WEBUI_USERNAME、WEBUI_PASSWORD、WEBUI_BIND、WEBUI_PORT
docker compose config -q
docker compose up -d --no-build --force-recreate
docker compose logs --tail=100
```

保留之前的 `.env`、`config.yaml` 与 `data/`。V1.6 继续沿用 `webdav-github-sync:1.1` 运行环境镜像。旧镜像必须存在；如不存在才需要首次构建。此次需要重建容器，因为新增端口和启动命令，但不需要重建镜像。

普通源码或网页升级：停止容器，替换 `app/` 目录内文件，`docker compose start` 即可。更改 `.env` 或 compose 时使用 `docker compose up -d --no-build --force-recreate`。仅新增底层依赖才需要重新构建镜像。

## 自定义列示例

```yaml
output_fields:
  - column: H
  - column: D
    prefix: '延迟:'
    suffix: 'ms'
  - column: F
    decimals: 2
    suffix: 'MB/S'
field_separator: ' '
keep: last
```

生成 `48.36.136.55 #HKG 延迟:35ms 18.36MB/S`。只要 A 列有内容就输出，其他字段为空自动跳过，0 不是空值。`output_fields: []` 仅输出 IP。XLS/CSV 等沿用 V1.2 解析器。IP 去重针对合法 IPv4/IPv6；非标准 A 值按原规则保留。

## 测试与限制

```bash
PYTHONPATH=app python -m unittest discover -s tests -v
```

V1.7.2 共 55 项自动化测试通过（46 项 V1.7.1 回归、9 项新增测试），JavaScript 语法检查通过。Chromium 使用内存页面及本地 HTTP API 测试桥完成折叠持久化、凭据显示隐藏、Token 单独保存、手动读取仓库、配置导入、统计及手机布局交互测试；GitHub 发现数据使用模拟响应。浏览器直接访问本地端口受环境限制，未进行真实 Docker、WebDAV 或 GitHub 联调。网页管理服务面向单管理员、可信内网/SSH 隧道。

## V1.8.1 — Cloudflare DNS 读取诊断与兼容修复

- DNS 列表读取直接以当前账户的域名列表校验 Zone ID 与域名归属，避免额外请求域名详情造成的 403；执行任务时，域名详情遇到 403 也可回退到同样的归属及 active 状态验证。
- DNS API 错误显示具体操作、HTTP 状态、Cloudflare 错误码与脱敏后的官方错误消息。多域名读取时分别报告失败的域名并保留成功结果。
- 这不是绕过 Cloudflare 授权；若实际 DNS records 接口返回 403，需要核查 Token 的 Zone DNS 权限、资源范围、IP 限制等。
- 不增加依赖，原配置和数据保留。停止容器、覆盖增量包、启动容器，刷新页面即可。155 项单元测试通过；未连接真实 Cloudflare 账户联调。

## V1.8.2 — DNS 托管记录管理

- 「系统设置 → DNS 托管配置 → 托管域名」独立展开/收起；通过保存并应用持久化折叠状态。
- 域名关键字按完整 DNS 名称进行不区分大小写的包含匹配，空值读取全部。筛选直接使用 Cloudflare `name.contains` 参数并在本地复核。关键字为当前页面会话状态。
- DNS 列表固定表头、首列复选框；查看记录按名称和类型单独读取具体记录，A/AAAA 可修改 IP，其他类型只读值或删除。可删除单条记录或整个记录组。
- 支持全选当前结果、批量删除及批量开启/关闭代理（A/AAAA/CNAME 且可代理）。所有写入需要确认，操作前重新读取并核对记录快照；单个域名最多 200 项变更，多个域名分别提交并显示结果。API 提交后刷新列表；若网络中断，重新读取确认，不盲目重试。外部并发操作仍可能在核对和提交之间发生。
- DNS 自动任务可能重新生成手动删除或修改的记录，若要长期保留手动设置，请先停用关联 DNS 任务。手动与自动 DNS 写入在本进程中串行。
- 升级无需重新构建镜像：停止容器，备份 app，解压增量包至项目根目录，启动容器，浏览器强制刷新。保留 `.env`、`config.yaml`、`data/`。
- 测试：原有 155 项与新增 6 项单元测试；Chromium 模拟接口交互验证，实际 Cloudflare API 写入及 Docker 未联调。

## V1.8.3 — 多连接组、DNS 记录筛选及任务配置增强

### 升级（从 V1.8.2）

将 `ip-sync-v1.8.3-update.zip` 上传到服务器，进入原部署目录执行：

```bash
cd /opt/webdav-github-sync
docker compose stop
cp -a app app.v1.8.2.bak
unzip -o /opt/ip-sync-v1.8.3-update.zip -d .
docker compose start
```

浏览器强制刷新。无需重构镜像或新增依赖。增量包只有 app 与新版测试、说明，不覆盖 `.env`、`config.yaml` 或 `data/`。升级前也建议备份 `data/web-config.yaml`。

### 连接组

- 系统设置中的原 WebDAV / GitHub / Cloudflare 配置均为默认组；所有旧任务继续使用原连接及凭据，默认组没有迁移操作。
- 通过「多组连接管理」添加额外 WebDAV 连接、GitHub 仓库、Cloudflare 托管账户，分别设置名称、地址、认证、超时等。附加 GitHub 组支持手动读取仓库、分支和连接检测，附加 Cloudflare 组支持独立选择域名、读写 DNS 记录。附加组认证信息在「保存并应用」时一起保存。默认 GitHub 组原有独立保存 Token 功能不变。
- 同步任务选择 WebDAV 连接组和 GitHub 仓库组；WebDAV 表格汇总的源和目标仍使用同一 WebDAV 连接组。DNS 任务选择 Cloudflare 托管账户；当表格来自 WebDAV 时可选对应 WebDAV 组。本地表格仍共用 data/local-tables。
- 禁止两个启用任务写入同一 GitHub 仓库、分支、路径或同一 WebDAV 根地址及目标路径。请勿配置不同 URL 别名指向相同实际目标。
- 配置导出不包含组内账号密码和 Token；导入按组 ID 保留本机已有认证信息。额外组不继承默认组环境变量凭据。每类最多添加50个附加组。
- 新增组的 GitHub 本地提取结果使用 `data/profile-output/<组ID>/`，默认组继续使用 `data/output/`。

配置示意（仅新增部分；无需手工编辑）：

```yaml
profiles:
  webdav:
    dav2:
      label: 备用存储
      url: https://dav2.example.com/dav
      timeout: 30
      verify_ssl: true
      max_download_mb: 30
  github:
    repo2:
      label: 备用仓库
      owner: yourname
      repo: backup
      branch: main
  cloudflare:
    cf2:
      label: 第二个CF账户
      zones: []
# 同步任务可设置 webdav_profile: dav2、github_profile: repo2
# DNS 任务可设置 cloudflare_profile: cf2、webdav_profile: dav2
# 省略或设置 default 仍为原配置组
```

### DNS 记录管理

读取 DNS 记录后，使用「打开筛选」显示域名、名称、类型、数量、代理状态列筛选。原有服务器端域名关键字查询保留。表头及筛选行固定。全选仅选当前可见结果，调整筛选会清除选择，避免误操作。

记录详情支持新增记录值、修改 A/AAAA IP、删除单条及对可代理记录切换小黄云。「新增记录组」弹窗选择域名，填写完整记录名称、类型、值、TTL、代理状态；创建支持 A、AAAA、CNAME、TXT。TXT 不支持代理，CNAME 与 A/AAAA 同名冲突由 Cloudflare 拒绝。操作仍需确认，现有记录组写入前核对快照；创建时核对记录组不存在。自动化 DNS 任务可能覆盖手动修改，必要时先停用任务。

### DNS 任务

- 执行策略可独立展开收起，保存配置后记住状态。
- 选择文件或修改路径后自动读取表头与国家值，也可手动点「读取表格列及国家」。国家/IP/日期列提供实际表头下拉选项，仍可手工填写；国家列改变后重新读取国家值。表头来自起始行的上一行。
- 新任务默认全部国家，不限制；取消「全部国家」可多选真实表格中的国家/地区，也可输入。原有国家过滤规则不变。
- 复制任务插入在原任务之后，使用唯一名称，默认停用；配置新的记录名后再启用，防止相同目标重复写入。
- `delay_seconds` 可设0（立即）至604800秒。关联同步任务成功或正常无变化检查后，独立排队，不阻塞其他同步任务。等待期间重复触发合并到已有队列，不无限推迟；手动执行立即运行并取消该等待。关联任务失败不会新增 DNS 等待项。延迟队列目前在内存中，重启后依据下一次关联任务的成功检查重新排队，非持久定时作业。

### 验证范围

161项原有回归 + 8项新测试，共169项通过；JavaScript 语法检查通过。使用 Chromium 内存页面与模拟 API 验证记录筛选、新增弹窗及请求、多组连接添加、表头与国家选择、任务复制。受环境浏览器访问策略限制，真实网络端到端测试未完成；真实 Cloudflare 写入、GitHub、WebDAV、Docker 环境尚未联调。新增类型暂不包含 MX/SRV 等需要专用字段的记录。

## V1.8.7（基于 V1.8.6）

- DNS 总览显示关联同步任务的实际轮询间隔、预计下次执行时间；已进入延迟队列时显示真实计划时间，关联任务运行中则等待其完成。没有关联任务的 DNS 任务仅手动执行，不虚构轮询时间。关联任务失败、网络耗时或队列等待会使预计时间变化。
- 系统设置 → DNS 托管配置 → 托管域名：新增「读取全部 / 按设置读取」。后者通过「设置关键词」弹窗管理多个包含匹配关键词及精确匹配域名，可从已读取的 DNS 记录中多选，也可在弹窗单独读取全部记录供选择。两类条件按 OR 合并，相同记录 ID 去重。每类最多50项。按设置读取且未指定任何条件时不读取全部。
- 每个 Cloudflare 连接组独立保存读取范围，确定后点击「保存并应用」。切换至读取全部不会删除已设置的范围。此设置仅控制系统设置中的记录浏览，不影响 DNS 自动任务或任务中的独立读取记录按钮。
- 升级前停止容器，备份 app 与 data，解压 ip-sync-v1.8.7-update.zip 到项目根目录，docker compose start，刷新网页。依赖及 Docker 配置不变。增量包包含 app 全部源码，不覆盖用户配置或数据。
- 测试：184 项 Python 自动化测试通过（含原179项）；JS 语法检查通过；Chromium 内存页面模拟 API 交互验证预计时间、关键词/域名联合读取、保存及重新加载。真实 Cloudflare/Docker 和手机未联调。
# IP Sync V1.8.16 — DNS 读取分组修复

基于 V1.8.15 完整安装包修改。仅调整分组设置的前端交互及版本标记，不改变 DNS 自动任务、Cloudflare 写入或配置结构。

- 打开「设置分组」自动读取已选托管域名的完整 DNS 清单。当前分组所有已设置的完整域名优先显示并勾选，与接口是否返回该名称无关。统一小写、去除尾部点号和首尾空白后匹配并去重。
- 已设置但本次 API 清单未返回的名称明确标记，不会默默移除；读取失败或部分失败时亦保留原配置。
- 添加关键词自动读取；完整读取成功后，将各分组有匹配结果的关键词替换为实际完整域名，去重并自动勾选。未匹配的关键词保留；部分读取失败不转换；超过每组50个指定域名或所有勾选组共200个读取条件的上限时保留该关键词，避免截断。转换后是固定域名列表，不会自动纳入未来新增的同关键词记录。
- 点「确定」应用至网页表单，再点「保存并应用」持久化。取消分组设置不保存转换。

## 升级（V1.8.15 → V1.8.16）

```bash
cd /opt/webdav-github-sync
docker compose stop
cp -a app app.v1.8.15.bak
unzip -o /opt/ip-sync-v1.8.16-update.zip -d .
docker compose start
```

浏览器 Ctrl+F5 强制刷新。无需重构镜像、无需增加依赖。增量包不覆盖配置、认证信息或 data 目录。

## 验证与限制

228项原有 Python 回归测试通过；Chromium 模拟接口测试通过（已保存域名回显、大小写及尾点、接口缺失名称、关键词转换、无匹配/部分失败保护、数量上限、取消）。未连接真实 Cloudflare 或 Docker；无法确认截图中部分域名未返回是否由实际 API 数据造成，新版会明确区分。没有对用户 DNS 记录执行写入。
# IP Sync V1.8.17 — 域名映射与可视化链接命名

基于 V1.8.16 完整源码。仅扩展 DNS 批量链接生成工具及其配置校验，不改变普通同步、DNS 自动化任务或 Cloudflare 写入规则。

## 使用方法

进入系统设置 → DNS 托管配置 → 批量链接生成。

1. 在「域名关键词映射」中设置关键词和标签，例如 sg → 新加坡、jp → 日本、kr → 韩国、hk → 香港、us → 美国、sj → 随机。默认提供这六条可修改的示例。匹配子域名第一段，不区分大小写；完整域名作为关键词时精确匹配。如果有多个匹配，取最长关键词，同长度按设置顺序。未匹配则显示完整域名。
2. 在「命名规则 · 自由组合」中添加、编辑、上移、下移或删除任意组成项：自定义内容、域名（映射标签）、数字序号、大写字母序号、小写字母序号、完整域名、子域名、原链接名称。按从上到下的顺序拼接，不自动添加连接符。自定义内容中的“域名”也会替换为映射标签。
3. 点击「套用示例」，即可获得组合：电信优选 + 数字序号 + |美国|TCP| + 域名标签 + |8443。数字序号起始1、递增，字母序号起始1对应A/a；超过Z后是AA、AB。递减不能低于1，否则提示调整起始位置。数字、字母序号以读取的去重域名顺序生成。
4. 读取分组记录，查看真实域名、标签、实时生成名称。每个域名只生成一条链接，A/AAAA 同名记录也会去重。修改映射或规则不会要求再次读取。
5. 粘贴原始 VLESS 模板，生成链接、复制全部或下载TXT。仅替换 @ 后的域名及 # 后的 URL 编码名称，端口、UUID、SNI、Host、查询参数均保留。
6. 点击页面「保存并应用」，保存当前账户的映射和命名组合。不同 Cloudflare 账户独立保存。模板及生成链接仅在浏览器当前页面内存处理，不写入配置或日志。刷新或重新渲染页面后需要重新输入原链接及读取记录。

每账户最多100条映射，命名组合最多40项，单个名称最多1000字符。既有账户未设置命名规则时使用示例；不影响其他任务。读取分组失败或部分失败时停止生成，以免漏掉域名。

## 升级（V1.8.16 → V1.8.17）

```bash
cd /opt/webdav-github-sync
docker compose stop
cp -a app app.v1.8.16.bak
unzip -o /opt/ip-sync-v1.8.17-update.zip -d .
docker compose start
```

浏览器 Ctrl+F5 强制刷新。无需构建镜像或增加依赖。增量包仅覆盖 app 内修改过的程序文件，不覆盖配置或数据。

## 测试与限制

228项原有 Python 测试和4项新增配置测试，共232项通过。Chromium 模拟 API 交互通过：读取去重、映射、实时预览、数字序号、递减字母序号、查询参数不变、配置保存、390px页面无横向溢出。JavaScript语法检查通过。未进行真实 Cloudflare、Docker 及手机环境联调；未尝试使用生成的链接连接服务器。旧 XLS 实际文件解析仍未验证。


---

# IP Sync V1.8.20 — 优选汇总状态

基于 V1.8.19，在首页增加第三个状态页签「优选汇总状态」。不改变原有同步及 DNS 执行逻辑，也不增加依赖。

## 使用

打开运行总览 → 优选汇总状态。默认选择最近成功统计过的表格；首次使用优先选择目标文件名为 `优质IP保留电信.xlsx` 的已启用汇总任务，否则选择列表首项。可切换其他已启用的本地或 WebDAV XLSX 汇总任务。点击 1、3、7、15、30 天，即从该任务的**目标汇总工作表**读取实际文件，不是源测速文件，也不是本次同步预览文件。

统计周期按容器当地自然日计算，包含今天。例如 11/26 选择 3 天，包含 11/24、25、26。读取 A 列日期、B 列 IP，自动按表头查找国家/地区列（常见完整输出为 J 列），支持自定义列顺序，只要保留唯一的国家/地区表头。按标准 IPv4/IPv6 全局去重，重复 IP 以最新日期为准，同日取最后一行。无效日期、无效 IP、未指定地址 0.0.0.0 和 :: 不计入有效 IP；空国家列单独计数为未填写国家/地区。国家名称沿用原表，不主动合并同义地区名。无匹配结果显示 0。表头缺失或重复时提示错误，不猜列号。

显示 IP 总数、覆盖国家/地区数、数量最多地区，以及各地区 IP 数及占比，按数量降序排列。首次无统计结果时显示提示。不同汇总文件独立保存最近一次成功统计快照；切换时间周期成功后替换该文件的旧快照。刷新页面、重启容器或普通状态轮询不会重读 XLSX；打开页签仅恢复已保存的快照。手动点击相同周期也会重新读取。读表失败保留旧快照及其时间范围。快照存在 `data/quality-summary.json`，不含原始 IP 或认证信息。不修改源或目标表格，不触发同步，不调用 Cloudflare。表格原先已按 IP 去重，故这里是当前汇总表仍保留的数据统计，不是每日历史新增记录累加。

## 升级

将增量包上传至 /opt，执行：

```bash
cd /opt/webdav-github-sync
docker compose stop
cp -a app app.v1.8.19.bak
unzip -o /opt/ip-sync-v1.8.20-update.zip -d .
docker compose start
```

刷新浏览器（Ctrl+F5）。保留 .env、config.yaml、compose.yaml、data/；不重建镜像。需要回退时停止容器，用备份的 app 目录恢复并重新启动。新增快照文件不影响旧版。

## 测试

原有 236 项测试及新增 6 项测试通过，覆盖日期窗口、去重、国家列识别、无效数据、重启持久化、失败保护、WebDAV 只读接口。Chromium 模拟交互测试通过（桌面和 390px 移动宽度）；JavaScript 语法检查通过。截图为模拟统计结果。未使用真实 Docker、WebDAV、用户实际 XLSX 联调。


# IP Sync V1.8.21 — 命名规则独立分组

基于 V1.8.20 完整源码。域名映射分组仍独立匹配；新增命名分组，每个分组选择一个映射组及一个具体标签，各自保存命名组合，按组顺序输出，组内独立编号（按所配置的起始值及方向）。支持复制、添加、删除及上下移动命名分组。多个分组同时匹配时使用第一个，未匹配域名会阻止生成并提示，防止遗漏。

## 使用
1. 在 DNS 托管配置 → 批量链接生成 → 域名关键词映射中，确保运营商组有 zdx → 电信优选、zlt → 联通优选等标签，地区组有 hk → 香港等标签。
2. 打开命名规则，选择运营商作为拆分依据，点击「创建命名分组」。程序为各映射标签建立独立规则，复制现有组合，首项文字或映射替换为所选映射组引用；存在独立地区组时，旧版全局域名标签改为地区组。请核对预览并按需要调整每组规则。
3. 组内可用「映射组 · 运营商」、数字序号（从 1 递增）、自定义文字 |美国|TCP|、「映射组 · 地区」、自定义文字 |8443。复制分组后优先选择同映射组中尚未使用的标签，否则需手动选择。每组可独立配置。
4. 点击确定、保存并应用，读取分组记录并生成链接。旧版单一规则在主动创建命名分组前保持不变；可显式切回原单一规则。

## 升级（1.8.20 → 1.8.21）
```bash
cd /opt/webdav-github-sync
docker compose stop
cp -a app app.v1.8.20.bak
unzip -o /opt/ip-sync-v1.8.21-update.zip -d .
docker compose start
```
刷新浏览器。升级包只包含修改的程序文件和说明，不覆盖 .env、config.yaml、compose.yaml 或 data/。无需构建镜像或新增依赖。配置新增可选 link_naming.rule_groups，旧版配置兼容。

## 验证及限制
247 项 Python 单元测试通过（原有242项、新增5项）。Chromium 模拟交互测试验证电信、联通、移动域名分组、独立编号、复制、取消、保存、未匹配提示、旧版交互和移动端布局。JavaScript 语法检查通过。尚未进行真实 Docker、Cloudflare 或实际链接连接测试。最多100个命名分组，每组40个组合项，映射组原限制不变。原链接及输出仍只在浏览器内处理。
