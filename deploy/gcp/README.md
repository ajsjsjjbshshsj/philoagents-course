# Google Cloud 小规模试玩配置

适用于单台 2 核 4 GB Ubuntu 24.04 VM。Caddy 同域提供 3D 默认入口、2D 静态页面、HTTP 和 WebSocket。API 单进程上限 1500 MiB，MongoDB 1100 MiB，Caddy 160 MiB。发布期间临时并行两套 API，先检查内存和可用磁盘。

**已有试玩服务器**请直接阅读[发布与回退](RELEASE.md)。不要在已有服务器上执行初始化、覆盖 .env、清空数据卷或重新导入资料。统计采集和生产发布默认关闭。查看[试玩指标与预算](TRIAL.md)。`Caddyfile` 若新增 API 转发路径，完整发布会原位更新 `/opt/philoagents/Caddyfile` 并 reload；只改反代时按 [RELEASE.md 的 Caddyfile 说明](RELEASE.md#caddyfile-新增转发路由) 在现网文件上补路径，不要用仓库模板覆盖蓝绿配置。

## 开发与生产切换

- 开发环境沿用 philoagents-api/.env，默认 EMBEDDING_PROVIDER=local，已有本地 BGE-M3 缓存可继续使用。开发机临时试用托管检索时改成 siliconflow 并设置 SILICONFLOW_API_KEY。改动后重启后端。
- 生产 Compose 固定使用 siliconflow。生产镜像不含本地模型和训练框架。如果要恢复本地推理，使用开发环境及完整依赖，不能只改精简镜像的变量。离线入库仍在开发机使用原有脚本。
- 12 人英文检索沿用 BAAI/bge-m3、1024 维、0.45 阈值和当前排序。旧版 Atlas 专属人物的 384 维工具在生产环境返回无资料，仍可对话。普通 MongoDB 只负责存取，向量相似度由 API 内存计算。
- 托管模式仅发送检索查询（最多 512 字符，可能含玩家原话或工具选择的查询）。不上传全部聊天历史或整库。对外试玩时应说明此第三方处理。Qwen 仍负责生成回复。
- HTTP 客户端使用连接池，每个网络阶段默认超时 1.5 秒，等连接上限 0.1 秒。服务异常、认证失败、限流或向量无效时跳过取证，继续按角色和历史对话。默认冷却 15 秒，下一次有效问题自动尝试恢复。连接池满只跳过当前请求。不会启动本地模型。此机制不覆盖 Qwen 或数据库本身不可用。

## 仅在新机器上准备

1. 在本目录复制 .env.example 为 .env。分别填写同域的 API_DOMAIN 和 GAME_ORIGIN，如 game.example.com 和 https://game.example.com。使用两个独立的随机十六进制数据库密码。复制 backend.env.example 为 backend.env，替换其中的 DB_PASSWORD 为 .env 中的 APP_DB_PASSWORD，再独立生成 SESSION_SECRET 并填写两家模型密钥。后端文件只挂载给 API。不要将这两个文件打进镜像或在日志打印展开的配置。游客仍可不登录直接进入柱廊。若要开放注册验证码，再按下面的邮件与短信说明填写可选项；不配时保持 disabled，不影响启动和健康检查。
2. 在 Linux 上准备持久化目录。只在新机初始化空账本。保留目录的写权限以便 SQLite 创建事务日志。已有账本迁移需连同数据库另行备份。
3. 本地前端运行 npm ci 与 npm run build-nolog，将 dist 内容放入 site/。生产前端保持 PHILOAGENTS_API_URL 未设置，使用当前 HTTPS 域名。Caddy 公开 TCP 80 和 443，8000 和 27017 不映射到主机。管理访问独立限制。

```sh
chmod 600 .env backend.env
sudo chown 10001:10001 backend.env
sudo install -d -m 700 -o 10001 -g 10001 ledger
mkdir -p site
```

## 可选：账号邮件与短信

登录页为 `/login.html`，接口前缀 `/auth/*`，须包含在 Caddy `@api` 白名单中。密码以 Argon2id 保存，会话令牌只存哈希，浏览器通过 HttpOnly Cookie 保持登录。验证码不会出现在 HTTP 响应里。

- `EMAIL_MODE`：默认 `disabled`，发信失败关闭。本地开发可设 `console`，验证码只打印到 API 标准输出。生产使用 `smtp`，并填写 `SMTP_HOST`、`SMTP_PORT`（465 走 SSL，其余端口先 STARTTLS）、`SMTP_FROM`，如需认证再填 `SMTP_USERNAME` 与 `SMTP_PASSWORD`。
- `SMS_MODE`：默认 `disabled`。本地开发可设 `console`。对接短信网关时设 `webhook`，填写 `SMS_WEBHOOK_URL`，可选 `SMS_WEBHOOK_TOKEN`。网关接收 JSON：`phone`、`purpose`、`code`、`message`。
- 不配置上述发送通道时，现有部署仍可启动，健康检查不受影响；注册、找回和绑定会提示验证码发送暂不可用。不要把 SMTP 或短信密钥写进仓库、镜像或日志。

## 仅校验文件

在本目录使用 Docker Compose v2 或更新版本。以下命令只检查配置和构建镜像。

```sh
docker compose config --quiet
docker compose build api
```

## 获准上线后首次初始化

先启动空数据库，再导入知识库，最后启动 API。init-mongo.js 只在空卷首次运行，给应用独立的 philoagents 库读写账号。已有卷直接修改 .env 不会轮换数据库密码。MongoDB 数据卷和 TLS 数据卷要保留，并按下面的定期备份与试恢复执行。

从开发库用 MongoDB Database Tools 导出下面两个集合，各自一个文件。示例是 Bash，DEV_URI 和 DEV_DB 需指向实际开发库。使用工具的文件输出参数，避免对二进制归档进行文本转码。

```sh
for c in portrait_english portrait_english_active; do
  mongodump --uri="$DEV_URI" --db="$DEV_DB" --collection="$c" --gzip --archive="$c.archive"
done
```

只传输这两个归档到目标机本目录。不要带入开发聊天、检查点或 V4 实验集合。在空目标库执行，DEV_DB 设为源库名称。先还原文档，后还原生效清单。没有删除现有数据的操作，重复导入可能产生重复键错误。

```sh
docker compose up -d --wait mongo
for c in portrait_english portrait_english_active; do
  docker compose exec -T mongo sh -ec 'mongorestore --host 127.0.0.1 -u game -p "$APP_DB_PASSWORD" --authenticationDatabase philoagents --gzip --archive --stopOnError --nsFrom="$1.$2" --nsTo="philoagents.$2"' sh "$DEV_DB" "$c" < "$c.archive"
done
docker compose up -d --wait api caddy
```

## 验收

- GET /health 返回进程状态、提供方 siliconflow、speakers 12 和 retrieval ready。该接口不触发计费调用，ready 表示索引就绪且允许尝试请求。故障冷却期或缺少索引时返回 degraded 和 HTTP 200，避免反复重启。更新知识库后重启 API 重新载入。
- 用真实域名从两个入口验证会话、WSS 流式输出、历史恢复及知识检索。用 docker stats 观察单机内存与 CPU，并检查限流、日志、云账单和外部 API 配额。
- 前端回滚时同步检查 GAME_ORIGIN。保留上一个可用 API 镜像和数据库备份，生产回滚无需重算 BGE 向量。

## 定期备份与试恢复

备份不停止 API、Caddy 或 MongoDB，也不重建数据卷。`backup.py` 在运行中的 `mongo` 容器里对 `philoagents` 库执行 `mongodump --gzip --archive`，并用 SQLite 在线 `backup()` 复制 `ledger/daily.sqlite`，避免直接 `cp` 热文件。产物是带 UTC 时间戳的 `philoagents-backup-YYYYMMDDTHHMMSSZ.tar.gz`，内含 `mongo.archive.gz`、`daily.sqlite`、`manifest.json` 和 `SHA256SUMS`，旁边另有 `.tar.gz.sha256`。

目录权限：备份目录 `0700`，归档与校验文件 `0600`。默认写到 `/var/backups/philoagents`。可用 `--keep-count` / `--keep-days` 清理过期份，`--offsite-dir` 或 `--offsite-hook` 做异机同步。钩子只接收归档路径，不要把数据库口令写进钩子或日志。

把 `backup.py`、`restore_drill.py` 放到 `/opt/philoagents/`，并参考 `systemd/` 里的 `.service` / `.timer`。先手动跑通一次再启用定时器。

```sh
sudo install -d -m 700 /var/backups/philoagents
sudo python3 /opt/philoagents/backup.py --root /opt/philoagents --dest /var/backups/philoagents
sudo python3 /opt/philoagents/restore_drill.py /var/backups/philoagents/philoagents-backup-*.tar.gz --compose-dir /opt/philoagents
sudo cp systemd/philoagents-backup.* systemd/philoagents-restore-drill.* /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now philoagents-backup.timer philoagents-restore-drill.timer
```

试恢复会先核对外层与包内 SHA256，再把 SQLite 恢复到临时文件，把 MongoDB 恢复到 `philoagents_drill_*` 临时库，核对 `daily` 表和集合可读、记录数有效，然后删除临时库。脚本拒绝把结果写回生产库 `philoagents` 或生产账本 `ledger/daily.sqlite`。
