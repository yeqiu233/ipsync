#!/usr/bin/env bash
set -euo pipefail
umask 077
[[ $(id -u) == 0 ]] || { echo '请使用 sudo 或 root 执行'; exit 1; }
here=$(cd -- "$(dirname -- "$(realpath "$0")")" && pwd)
project=$(realpath "$here/../..")
[[ -f "$project/app/webui.py" && -d "$project/data" && ! -L "$project/data" ]] || { echo '未找到 IP Sync 部署'; exit 1; }
compose=(docker compose -p ipsync-joplin -f "$here/compose.yaml")
docker compose version >/dev/null
case "${1:-install}" in
 install)
  dir="$project/data/joplin"
  [[ ! -L "$dir" ]] || { echo '拒绝符号链接数据目录'; exit 1; }
  install -d -m 700 -o 10001 -g 10001 "$dir"
  "${compose[@]}" up -d --build
  echo 'Joplin 组件已启动；请在 IP Sync 的笔记管理配置同步目标。首次同步前先导出 JEX 备份。'
  ;;
 stop) "${compose[@]}" stop ;;
 start) "${compose[@]}" up -d --no-build ;;
 status) "${compose[@]}" ps ;;
 logs) "${compose[@]}" logs --tail=100 ;;
 uninstall) "${compose[@]}" down; echo '组件已移除；笔记缓存和配置保留在 data/joplin，未删除。' ;;
 *) echo '用法: install.sh [install|start|stop|status|logs|uninstall]'; exit 1 ;;
esac
