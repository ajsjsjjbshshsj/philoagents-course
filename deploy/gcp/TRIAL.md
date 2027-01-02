# 试玩指标与预算

## 采集边界

只统计 3D 入口。构建变量 PHILOAGENTS_ANALYTICS=1、后端 ANALYTICS_ENABLED=true、有效 SESSION_SECRET 和玩家当次主动勾选需要同时满足。发布工作流的 analytics 选项同步两个开关，默认关闭。DNT 或 GPC 开启时不呈现勾选项。未勾选无需额外请求，2D 入口不启动统计。仅会话拒绝（401）时续签并用同一事件 ID 重发一次，其他采集异常不重试，事件可能丢失。

POST /events 使用签名会话，独立限制每个玩家每个限流窗口 60 次。服务器写入独立的 MongoDB trial_events 集合。时间取服务器时间，actor 由会话玩家 ID 做带密钥、独立用途前缀的 HMAC 得到。原始玩家 ID、聊天正文、IP、浏览器 UA、分享对象和卡片图片不进入该集合。ID 仅做假名化，同一玩家的多次访问仍可关联。事件以玩家及随机事件 ID 去重。TTL 设置为 30 天，实际删除由 MongoDB 异步执行。基础对话存档与运维日志有各自的数据范围。

## 查询日报

通过受控主机终端读取，未开公网报表接口。替换服务名为当前版 api、blue 或 green。默认查看北京时间前天，便于等待完整次日。也可附加最近 30 天内的日期 YYYY-MM-DD。

```sh
docker compose exec -T blue python -m philoagents.infrastructure.trial_report
```

| 字段 | 计算方法 |
| --- | --- |
| players | 当天自愿参与并开始漫游的去重玩家 |
| opened / replied | 成功显示开场 / 收到一轮非空回复，固定开场不算轮数 |
| three_turns / ten_turns | 当天同一次页面访问、同一个角色累计完成至少 3 / 10 轮 |
| two_speakers | 当天至少和两位不同角色完成对话 |
| card / save_click | 成功生成石板 / 点击保存链接。隐藏原话后重新渲染不重复统计同一张卡 |
| share_click / share_resolved | 点击系统分享 / 系统分享调用成功返回。无法确认实际发布、截图或长按保存 |
| failure | 对话期间出现请求失败的玩家数 |
| next_day_pct | 当日参与者次日再次同意并开始漫游的比例。次日未结束时为 null |
| first_chunk_p95_ms | 从发送到首个可见 WebSocket 文本片段，按完成请求取 P95。HTTP 回退没有首片段样本 |
| touch_ge_30fps_pct | 触控访问中首次连续 5 秒前台漫游的平均帧率达到 30 FPS 的样本比例 |

unique 是去重人数，pct_of_players 的分母为 players。跨日长会话会按事件日期拆分，重新进入页面创建新访问。性能指标同时输出样本数。换设备、清缓存、轮换会话密钥及自愿参与会影响留存。客户端事件只用于趋势分析，不作为计费或奖励凭据。

## 预算规则

- 线上延用 /ledger/daily.sqlite。daily(day, used) 的 used 为人民币千万分之一元。每天 10 元，按请求获准时的北京时间归属日期，不通过清表重置。跨日完成也结算到原日期。
- 生产对话、辩论和圆桌使用[北京区 qwen4-35b-a3b](https://help.aliyun.com/zh/model-studio/qwen4-35b-a3b)，关闭思考。每百万 token 输入 0.4 元、输出 2.4 元，单次最多输出 2048 tokens。沿用北京时间每日 10 元的同一账本，不扣除免费额度或缓存折扣。硅基流动 BAAI/bge-m3 按免费处理。切换模型、地区或单价前需要更新预算实现和测试。
- 并发调用先原子预占再按 usage 结算。中断或缺少用量保留预占。若实际用量异常高于估算则按实际追加，不能保证云账单绝对封顶。预算只覆盖本游戏服务中的受管请求，其他脚本、外部调用和服务器费用不在内。
- 生产镜像默认要求 TRIAL_BUDGET_DB，自动发布拒绝缺失的原账本。本地开发默认关闭；若要模拟，给 TRIAL_BUDGET_DB 设置独立可写的本地 SQLite 路径，勿复制玩家数据或生产密钥。

在部署目录查看最近七条账本记录，不读取聊天和凭据。

```sh
docker compose exec -T blue python -c 'import sqlite3; print(sqlite3.connect("file:/ledger/daily.sqlite?mode=ro",uri=True).execute("select day,used/10000000.0 from daily order by day desc limit 7").fetchall())'
```
