# Google Cloud 小规模试玩配置

适用于单台 e2-medium（4 GB）、Ubuntu 24.04、50 GB 持久盘和独立静态站点。Docker Compose 仅运行 API、MongoDB 和 Caddy。建议在本机或构建机打包镜像和前端，避免占用试玩机器的内存。API 单进程上限 1500 MiB，MongoDB 1100 MiB（WiredTiger 缓存 0.35 GiB），Caddy 160 MiB。其余留给系统、容器运行时和突发负载。上线前需要在目标机器上检查并发和内存。

## 开发与生产切换

- 开发环境沿用 philoagents-api/.env，默认 EMBEDDING_PROVIDER=local，已有本地 BGE-M3 缓存可继续使用。开发机临时试用托管检索时改成 siliconflow 并设置 SILICONFLOW_API_KEY。改动后重启后端。
- 生产 Compose 固定使用 siliconflow。生产镜像不含本地模型和训练框架。如果要恢复本地推理，使用开发环境及完整依赖，不能只改精简镜像的变量。离线入库仍在开发机使用原有脚本。
- 12 人英文检索沿用 BAAI/bge-m3、1024 维、0.45 阈值和当前排序。旧版 Atlas 专属人物的 384 维工具在生产环境返回无资料，仍可对话。普通 MongoDB 只负责存取，向量相似度由 API 内存计算。
- 托管模式仅发送检索查询（最多 512 字符，可能含玩家原话或工具选择的查询）。不上传全部聊天历史或整库。对外试玩时应说明此第三方处理。Qwen 仍负责生成回复。
- HTTP 客户端使用连接池，每个网络阶段默认超时 1.5 秒，等连接上限 0.1 秒。服务异常、认证失败、限流或向量无效时跳过取证，继续按角色和历史对话。默认冷却 15 秒，下一次有效问题自动尝试恢复。连接池满只跳过当前请求。不会启动本地模型。此机制不覆盖 Qwen 或数据库本身不可用。

## 准备

1. 在此目录复制 .env.example 为 .env，限制为部署用户可读。三处密码分别用 openssl rand -hex 32 生成并独立保存。数据库密码使用十六进制以便嵌入 URI。API_DOMAIN 填后端域名，不含协议。GAME_ORIGIN 填玩家访问的前端 HTTPS 源，不加路径或末尾斜杠。密钥只放服务端。缺少必填项时 Compose 拒绝解析。不要共享展开后的 compose config。
2. 将 API 域名解析到 VM，公网只给 Caddy 开放 TCP 80 和 443，管理访问限可信来源。API 信任上游代理头，8000 和 27017 不映射宿主机端口。保持 edge 网络仅供 Caddy 和 API 使用。Caddy 自动处理 HTTPS 和 WebSocket，WebSocket 校验前端 Origin。
3. 在 philoagents-ui 目录设置公开构建变量 PHILOAGENTS_API_URL=https://api.example.com 后运行 npm ci 和 npm run build-nolog，将 dist 作为静态站点内容。两个入口是 /index.html 和 /3d.html，WebSocket 对应 wss://api.example.com/ws/chat。不要把后端 .env 复制到前端。

## 仅校验文件

在本目录使用 Docker Compose v2 或更新版本。以下命令只检查配置和构建镜像。

```sh
docker compose config --quiet
docker compose build api
```

## 获准上线后首次初始化

先启动空数据库，再导入知识库，最后启动 API。init-mongo.js 只在空卷首次运行，给应用独立的 philoagents 库读写账号。已有卷直接修改 .env 不会轮换数据库密码。MongoDB 数据卷和 TLS 数据卷要保留，并安排异机备份。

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
