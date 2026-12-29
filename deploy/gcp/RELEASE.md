# 同域试玩服发布手册

当前代码提供工作流和主机端脚本。仅在完成环境接入后使用。PR 和 main 的 push 运行 CI，均没有生产凭据或部署步骤。发布只由 production.yml 的 workflow_dispatch 触发，限定 main 和显式输入的完整提交 SHA。发布会针对该 SHA 再跑测试、构建前后端，短期保存同一运行的制品。生产环境审批后，使用通过测试的镜像和前端，不在 VM 编译。

## 一次性环境接入

1. 审核工作流及发布脚本，合入默认分支。在 GitHub 建立 production Environment，限制分支为 main，配置审批人。保护主分支和工作流文件。没有环境审批配置时，手动输入 SHA 是唯一的人为确认。
2. 按 [Google Cloud 的 GitHub Actions 联邦身份指南](https://cloud.google.com/iam/docs/workload-identity-federation-with-deployment-pipelines) 建立独立 WIF provider 与部署服务账号。将 OIDC 信任限制到本仓库的数字 ID、所有者 ID、main、production 和 production.yml。仅允许此主体模拟部署账号。CI 测试与打包作业不申请 id-token。
3. 确认部署账号有目标 VM 的 OS Login 管理登录权限，必要时授予该 VM 所附服务账号的使用权。该用户须能通过 sudo -n 运行部署。按 [OS Login 指引](https://cloud.google.com/compute/docs/oslogin/set-up-oslogin) 在测试机验证，**先保留可用的管理员恢复通道**。原试玩服用实例元数据 SSH 公钥，切换登录机制可能改变原登录方式。脚本不会自动切换登录设置或改防火墙。如限制来源 IP，选用能连接 VM 的受控运行器。
4. 在 production 设置下表变量。通过受信控制台核验 VM 主机公钥。在目标地域确认当前账本、服务端密钥、知识库与 TLS 卷已存在。不要把模型密钥、数据库密码、长期 SSH 私钥或服务账号 JSON 写入 GitHub。

| 变量 | 内容 |
| --- | --- |
| GCP_PROJECT | Google Cloud 项目 ID |
| GCP_WIF_PROVIDER | projects/项目编号/locations/global/workloadIdentityPools/池/providers/提供方 |
| GCP_DEPLOY_ACCOUNT | 部署服务账号邮箱 |
| GCP_VM_IP | 目标 VM 静态 IPv4 |
| GCP_OS_USER | 上述部署账号在 OS Login 的 POSIX 用户名 |
| GCP_HOST_KEY | ssh-ed25519 加空格和 Base64 公钥，不含主机名和注释 |
| GAME_DOMAIN | 与现有 API_DOMAIN 一致的域名，不含协议或路径 |

## 主机预检

现有 Ubuntu 24.04 主机使用 Python 3.12、systemd、curl 和 Compose v2。要求 /opt/philoagents 下已有项目 philoagents-prod、.env、backend.env（UID 10001，0600）、ledger/daily.sqlite、site、Caddyfile 与 compose.yaml。Caddy 绑定 ./site:/srv:ro 与 ./Caddyfile:/etc/caddy/Caddyfile:ro。既有 API 可以是 metered 或 api，之后使用 blue 与 green。只有已有 12 人索引且检索健康才允许发布。首次上线前核实账本路径和磁盘空间，并用 [README 中的备份与试恢复](README.md#定期备份与试恢复) 留下数据库、账本和配置副本。发布不重建 MongoDB 或 Caddy，不重置对话和预算。

## 发布与回退

- GitHub Actions → Publish approved game release → Run workflow → main，输入本次 main 完整 SHA。每次单独选择是否启用自愿统计，默认关。测试与构建通过并完成审批后才有云端操作。
- publish.sh 生成一次性密钥，注册 [25 分钟 OS Login 授权](https://cloud.google.com/sdk/gcloud/reference/compute/os-login/ssh-keys/add)，严格校验主机公钥，上传并校核 SHA256，退出时尝试移除授权。服务器使用文件锁和独立 systemd 临时服务。SSH 中断后先检查对应 philo-版本号 的 journal，避免重复发布。
- 候选后端共用同一 SQLite 账本与 MongoDB。先在内网验证候选，再热载 Caddy 同时切换静态根目录和 API。主机在本地通过正式域名校验 TLS、检索、两个入口、样式和脚本。切换前检查失败保留原路由。切换后主机自检失败则重新载入旧配置并停止候选。成功等待 125 秒再停止旧后端。长 WebSocket 仍可能中断。运行器上的最后公网探测失败只报告失败，不会因运行器网络问题自动撤销已成功的主机切换。
- 业务问题需人工回退时，先确认 previous.yaml 与 previous.Caddyfile 对应同一可用版本，并确认其中原服务名。下面的命令只在目标主机上经授权后执行。若自动回滚已经完成，不再重复切换。

```bash
cd /opt/philoagents
old=$(awk '/reverse_proxy [a-z]+:8000/{split($2,a,":"); print a[1]}' previous.Caddyfile)
sudo docker compose -p philoagents-prod -f previous.yaml up -d --no-deps --no-build --wait "$old"
sudo docker compose exec -T caddy wget -qO- "http://$old:8000/health"
```

确认返回 12 人 ready 后，将 previous.Caddyfile 原位写入现有挂载文件，重载并再查公网。保留数据库和账本。确认恢复后才停止退出流量的新版本。

```bash
sudo sh -c 'cat previous.Caddyfile > Caddyfile'
sudo docker compose exec -T caddy caddy reload --config /etc/caddy/Caddyfile --adapter caddyfile
sudo cp previous.yaml compose.yaml
```

每次保留先前配置，旧静态目录和镜像不自动删除。低于 2 GiB 可用空间时拒绝发布。定期检查磁盘，只清理确认不再使用的历史版本。不要在试玩服执行 smoke.py 或全局清卷操作。

## Caddyfile 新增转发路由

正式发布会读取本次制品里的 `Caddyfile`，按当前蓝绿上游和静态目录渲染后，**原位写入** `/opt/philoagents/Caddyfile`（保持 bind-mount 的 inode），再执行 `caddy reload`。`release.py` 不会重建 Caddy 容器，也不会改 `.env`、数据库或账本。因此只要走完整发布，仓库里新增的 `/recovery/*` 等 API 路径会随发布生效。

若只修正反代白名单、暂不发整包，须在目标主机经授权后手工同步，且**不要**把仓库模板直接覆盖到现网文件：模板仍写着 `reverse_proxy api:8000` 和 `root * /srv`，现网文件则是当前的 `blue`/`green` 与 `/srv/releases/<id>`。

```bash
cd /opt/philoagents
# 先备份，再只改现网文件里的 @api path 一行，补上缺失路径，例如 /recovery/*
sudo cp Caddyfile Caddyfile.bak
sudoedit Caddyfile
# 原位保存，不要 mv 换 inode
sudo docker compose exec -T caddy caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
sudo docker compose exec -T caddy caddy reload --config /etc/caddy/Caddyfile --adapter caddyfile
```

校验失败时用 `Caddyfile.bak` 原位写回并重新 reload。改完后用浏览器或 `curl` 确认 `POST /recovery/status` 不再落到静态文件 404，并复查 `/health`、两个入口和 WebSocket。

## 本地验证

在仓库根目录运行以下命令。测试使用随机 Compose 项目、无宿主机端口、隔离网络、模拟凭据与合成索引。结束时只清理测试项目。`python -m unittest discover -s deploy/gcp` 同时覆盖发布事务、备份打包、SQLite 热备、SHA256 校验、保留策略和试恢复，不需要 GCP 或真实数据库。

```sh
python -m unittest discover -s deploy/gcp
docker build -f philoagents-api/Dockerfile.prod -t philoagents-api:ci philoagents-api
python deploy/gcp/smoke.py philoagents-api:ci
```
