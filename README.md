# IP Sync

## 一、首次安装

环境要求：Docker、Docker Compose v2。

使用已授权的 GitHub 账号克隆私有仓库：

```bash
cd /opt
git clone https://github.com/yeqiu233/ipsync.git webdav-github-sync
cd webdav-github-sync
cp .env.example .env
chmod 600 .env
nano .env
```

设置 `WEBUI_PASSWORD`（至少 12 字符），默认用户名为 `admin`。WebDAV、GitHub 等业务配置可在登录后台后填写。

```bash
mkdir -p data
sudo chown -R 10001:10001 data
docker compose up -d --build
```

默认管理地址为 `http://127.0.0.1:8080`（仅服务器本机可访问）。远程访问请使用 SSH 隧道或安全的反向代理。

也可下载完整安装包，解压后进入项目目录，从复制 `.env.example` 开始执行上述安装步骤。

## 二、版本升级

先保存并关闭正在编辑的文件。将与当前版本匹配的增量升级 ZIP 上传到 `/opt`，替换下面的文件名后执行：

```bash
cd /opt/webdav-github-sync
PACKAGE=/opt/ip-sync-v1.9.16-update.zip
(
  set -e
  unzip -t "$PACKAGE"
  docker compose stop
  unzip -o "$PACKAGE" -d .
  docker compose start
)
```

上述示例适用于 V1.9.15 升级到 V1.9.16。升级前建议备份项目，升级后浏览器按 Ctrl+F5 刷新。

普通源码升级无需重建镜像；若新版明确要求更新运行环境，按该版本安装说明执行。保留 `.env`、`config.yaml`、`compose.yaml` 和 `data/`，不要提交生产配置到 GitHub。

在线一键升级功能尚未上线，目前使用增量包升级。
