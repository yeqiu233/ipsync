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
  # Verify the actual bridge, not just that Docker has accepted the start request.
  ready=false
  for ((i=0;i<30;i++)); do
    if "${compose[@]}" exec -T joplin node -e 'const h=require("node:http");const q=h.request({socketPath:"/joplin/bridge.sock",path:"/api",method:"POST",timeout:2000,headers:{"Content-Type":"application/json"}},r=>{let b="";r.on("data",d=>b+=d);r.on("end",()=>{try{process.exit(r.statusCode===200&&JSON.parse(b).ok?0:1)}catch{process.exit(1)}})});q.on("error",()=>process.exit(1));q.on("timeout",()=>q.destroy());q.end(JSON.stringify({action:"status"}));' >/dev/null 2>&1; then ready=true; break; fi
    sleep 2
  done
  [[ "$ready" == true ]] || { echo '组件未通过启动检查，请查看 install.sh logs'; exit 1; }
  echo 'Joplin 组件已启动；请在 IP Sync 的笔记管理配置同步目标。首次同步前先导出 JEX 备份。'
  ;;
 stop) "${compose[@]}" stop ;;
 start) "${compose[@]}" up -d --no-build ;;
 status) "${compose[@]}" ps ;;
 logs) "${compose[@]}" logs --tail=100 ;;
 decrypt)
  target="${2:-webdav}"
  [[ "$target" == webdav || "$target" == server ]] || { echo '同步目标只能为 webdav 或 server'; exit 1; }
  [[ -t 0 && -t 1 ]] || { echo '请使用交互式 SSH 终端'; exit 1; }
  [[ -d "$project/data/joplin/profiles/$target" && ! -L "$project/data/joplin/profiles/$target" ]] || { echo '找不到该 Joplin profile'; exit 1; }
  echo '请先确认没有正在运行的同步或备份，已做好原始笔记备份。'
  read -rp '停止独立组件并运行官方解密命令？输入 YES 确认：' confirm
  [[ "$confirm" == YES ]] || exit 1
  "${compose[@]}" stop
  trap '"${compose[@]}" up -d --no-build' EXIT
  "${compose[@]}" run --rm --no-deps -e "HOME=/joplin/profiles/$target" -e "XDG_CONFIG_HOME=/joplin/profiles/$target" joplin joplin --profile "/joplin/profiles/$target" e2ee decrypt
  echo '解密命令已结束，请回到 IP Sync 手动同步并检查笔记。'
  ;;
 uninstall) "${compose[@]}" down; echo '组件已移除；笔记缓存和配置保留在 data/joplin，未删除。' ;;
 *) echo '用法: install.sh [install|start|stop|status|logs|uninstall|decrypt webdav]'; exit 1 ;;
esac
