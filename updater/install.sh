#!/usr/bin/env bash
set -euo pipefail
umask 077
[[ $(id -u) == 0 ]] || { echo '请使用 root 或 sudo 执行'; exit 1; }
for cmd in git python3 docker systemctl; do command -v "$cmd" >/dev/null || { echo "缺少 $cmd"; exit 1; }; done
python3 -c 'import sys; assert sys.version_info >= (3, 10), "需要 Python 3.10+"'
docker compose version >/dev/null
if [[ $# -gt 0 ]]; then
  project=$(realpath "$1")
elif [[ -s /etc/ipsync-updater/project ]]; then
  project=$(realpath "$(cat /etc/ipsync-updater/project)")
else
  source_dir=$(docker inspect webdav-github-sync --format '{{range .Mounts}}{{if eq .Destination "/app/source"}}{{.Source}}{{end}}{{end}}')
  [[ -n "$source_dir" ]] || { echo '无法识别 IP Sync 源码目录，请指定部署路径'; exit 1; }
  project=$(realpath "$(dirname "$source_dir")")
fi
echo "检测到部署目录：$project"
[[ -f "$project/app/webui.py" && -f "$project/.env" && -d "$project/data" && ! -L "$project/data" ]] || { echo '未找到现有 IP Sync 部署'; exit 1; }
cd "$(dirname "$(realpath "$0")")"
install -d -m 700 /etc/ipsync-updater /var/lib/ipsync-updater
if [[ -f /etc/ipsync-updater/project ]] && [[ $(cat /etc/ipsync-updater/project) != "$project" ]]; then echo '此宿主机已配置其他 IP Sync 实例'; exit 1; fi
if [[ -z ${IPSYNC_UPDATE_TOKEN:-} && -f /etc/ipsync-updater/token ]]; then IPSYNC_UPDATE_TOKEN=$(cat /etc/ipsync-updater/token); fi
if [[ -z ${IPSYNC_UPDATE_TOKEN:-} ]]; then read -rsp '请输入 ipsync 仓库只读 GitHub Token: ' IPSYNC_UPDATE_TOKEN </dev/tty; echo; fi
[[ $IPSYNC_UPDATE_TOKEN =~ ^[A-Za-z0-9_]+$ ]] || { echo 'Token 格式无效'; exit 1; }
# Stop the existing timer before replacing its agent. Never interrupt a live upgrade.
if [[ -f /etc/systemd/system/ipsync-updater.timer ]]; then
  systemctl stop ipsync-updater.timer
  trap 'systemctl start ipsync-updater.timer || true' EXIT
  while :; do
    active=$(systemctl show ipsync-updater.service -p ActiveState --value)
    [[ "$active" != activating && "$active" != active && "$active" != deactivating ]] && break
    sleep 2
  done
fi
# No token is committed, passed as a command argument, or exposed to the container.
printf '%s\n' "$IPSYNC_UPDATE_TOKEN" > /etc/ipsync-updater/token
chmod 600 /etc/ipsync-updater/token
unset IPSYNC_UPDATE_TOKEN
printf '%s\n' "$project" > /etc/ipsync-updater/project
install -m 700 agent.py /etc/ipsync-updater/agent.py
cat > /etc/ipsync-updater/askpass <<'EOF'
#!/bin/sh
case "$1" in *Username*) printf '%s\n' 'yeqiu233';; *Password*) printf '%s\n' "$IPSYNC_UPDATE_TOKEN";; *) exit 1;; esac
EOF
chmod 700 /etc/ipsync-updater/askpass
cat > /etc/systemd/system/ipsync-updater.service <<'EOF'
[Unit]
Description=IP Sync host updater
After=docker.service network-online.target
Wants=network-online.target
Requires=docker.service
[Service]
Type=oneshot
ExecStart=/usr/bin/python3 /etc/ipsync-updater/agent.py
TimeoutStartSec=900
UMask=0077
EOF
cat > /etc/systemd/system/ipsync-updater.timer <<'EOF'
[Unit]
Description=Poll IP Sync update requests
[Timer]
OnBootSec=15s
OnUnitInactiveSec=15s
Unit=ipsync-updater.service
[Install]
WantedBy=timers.target
EOF
systemctl daemon-reload
systemctl stop ipsync-updater.timer
# Bootstrap upgrades from 1.9.15 straight to the current stable source.
python3 /etc/ipsync-updater/agent.py --bootstrap
systemctl enable --now ipsync-updater.timer
trap - EXIT
echo '在线升级服务已安装。请刷新 IP Sync，重新登录后进入 系统设置 → 系统更新。'
