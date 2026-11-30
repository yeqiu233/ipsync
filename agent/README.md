# 独立分布式同步代理（可选）

独立代理使用 Syncthing 作为节点间同步引擎，与 IP Sync 网页任务完全独立。各节点直接通过认证的设备 ID 建立 TLS 连接、交换文件版本和数据块，不需要 IP Sync 中心服务器在线。禁用协议压缩、公共发现、中继及自动接收共享目录；采用固定的内网/Tailscale 地址。默认不开放管理 Web 界面。

## 安装与配置

适用于 Debian/Ubuntu、systemd、Python 3.9+。在每台节点上将 `agent/ipsync-agent.py` 复制到服务器（例如 `/usr/local/sbin/ipsync-agent.py`），然后执行：

```bash
sudo python3 /usr/local/sbin/ipsync-agent.py install --listen tcp://0.0.0.0:22001
sudo python3 /usr/local/sbin/ipsync-agent.py id
```

安装使用系统 apt 仓库的 Syncthing 软件包，创建独立的非 root 用户和 systemd 服务，数据位于 `/var/lib/ipsync-agent`。不覆盖既有 Syncthing 配置。端口 22001/TCP 只应通过防火墙向可信节点开放；也可绑定实际的内网/Tailscale IP。每台节点应单独生成设备 ID，不要复制其他节点的证书或状态目录。

在 A、B、C 等每台机器上核对其他设备的 ID，并分别登记所有对端（以下为示意，替换真实 ID 和地址）：

```bash
sudo python3 /usr/local/sbin/ipsync-agent.py peer <对端设备ID> tcp://100.64.0.2:22001 --name B
```

为同一同步组选择相同的组 ID，各节点可以使用不同的本地路径。先备份文件并确认代理用户具有目标目录的读写权限（不自动递归修改目录权限）。

```bash
sudo python3 /usr/local/sbin/ipsync-agent.py folder mygroup /srv/shared <对端B设备ID> <对端C设备ID> --accept-deletions
sudo python3 /usr/local/sbin/ipsync-agent.py status
sudo python3 /usr/local/sbin/ipsync-agent.py logs
```

支持 start/stop 命令；配置修改会短暂停止并恢复原运行状态的代理。各节点可独立重启、断线重连。默认使用 Syncthing 简单版本控制，保留5个远端替换或删除的版本、30天清理规则；该引擎会传播删除，必须显式确认。它的冲突副本、版本管理和删除行为与 IP Sync 自研任务不同，不具备 IP Sync 的批量删除阈值审批功能。禁止将同一目录同时交给两个同步引擎管理。不要同步在线数据库文件。

独立代理尚未接入 IP Sync 网页中的节点状态、配置迁移及历史管理功能。配置生成测试不等于真实多台服务器通信测试。请先用测试目录确认权限、连接、删除及冲突处理。
