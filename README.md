# IP Sync V1.9.17

## 一、首次安装

需要 Linux、Docker Compose v2、Git、Python 3.10+ 和 systemd。在有权访问私有仓库的服务器上：

```bash
cd /opt
git clone https://github.com/yeqiu233/ipsync.git webdav-github-sync
cd webdav-github-sync
cp .env.example .env
chmod 600 .env
nano .env
mkdir -p data
sudo chown -R 10001:10001 data
docker compose up -d --build
sudo bash updater/install.sh /opt/webdav-github-sync
```

设置 `WEBUI_PASSWORD`（至少 12 字符），默认用户名 `admin`；管理地址 `http://127.0.0.1:8080`。远程访问使用 SSH 隧道或 HTTPS 反代。也可解压完整安装包后执行同样的初始化步骤。升级服务需本仓库 Contents 只读 Token（首次设置一次），不使用业务同步 Token。

## 二、现有版本首次接入在线升级（V1.9.15 / V1.9.16 → V1.9.17）

保存并关闭全部文件编辑窗口。以 root 在宿主机执行整段命令；输入仓库只读 GitHub Token（不回显）：

```bash
bash <<'IPSYNC'
set -euo pipefail
umask 077
[[ $(id -u) == 0 ]] || { echo '请切换 root 后重试'; exit 1; }
read -rsp 'GitHub 只读 Token: ' IPSYNC_UPDATE_TOKEN </dev/tty; echo
export IPSYNC_UPDATE_TOKEN
export LC_ALL=C
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"; unset IPSYNC_UPDATE_TOKEN' EXIT
cat > "$TMP/askpass" <<'EOF'
#!/bin/sh
case "$1" in *Username*) printf '%s\n' 'yeqiu233';; *Password*) printf '%s\n' "$IPSYNC_UPDATE_TOKEN";; *) exit 1;; esac
EOF
chmod 700 "$TMP/askpass"
GIT_TERMINAL_PROMPT=0 GIT_ASKPASS="$TMP/askpass" GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null git -c credential.helper= clone --depth 1 --branch main https://github.com/yeqiu233/ipsync.git "$TMP/source"
bash "$TMP/source/updater/install.sh" /opt/webdav-github-sync
IPSYNC
```

## 三、后续升级

打开 **系统设置 → 系统更新 → 检查更新 → 立即升级**。每小时自动检查，不会自动安装。升级前关闭文件编辑窗口；程序自动下载、备份、重启和检查，失败回滚。成功后自动刷新；首次从旧版升级需重新登录。保留 `.env`、`config.yaml`、`compose.yaml`、`data/`。运行依赖或升级协议变化时会阻止自动升级，按对应版本说明更新。两台服务器分别首次接入一次即可。
