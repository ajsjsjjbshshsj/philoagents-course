# PhiloAgents Analytics · 哲思大厅

独立的只读管理员站点。游戏客户端、登录令牌和聊天存档均与此站点隔离。生产默认无入口。PR 仅执行测试与构建，游戏手动发布工作流不打包管理镜像。

## 本地预览

从 philoagents-admin 目录执行，需 Python 3.12、uv、Node 20+、npm 和本机 Chrome。

```sh
uv sync --frozen --python 3.12
npm --prefix web ci
npm --prefix web run build
uv run --frozen pytest -q
uv run --frozen python -m philoagents_admin.preview
```

打开 http://127.0.0.1:8765/admin/ 。另开终端运行 `npm --prefix web run review`，在 screenshots 生成手机与桌面截图。仅此入口使用内存模拟数据和自动演示登录，限本机。生产镜像排除了预览入口与数据生成器。不要通过代理转发本地预览。

## 指标字典

- 仅包含自愿参与 3D 试玩者。所有日期按北京时间，今天尚未结束。最多选择含今天在内最近 30 天。采集开启前的数据无法恢复。换设备、清缓存、未同意和事件丢失会影响数值。无样本比率显示横线。统计来自客户端，不能用作结算依据。
- 今日参与人数按 enter 去重，比较昨天相同时间。近五分钟活跃仅指快照时有事件的玩家。日期区间样本数为区间内有 enter 的去重人数。首轮、三轮、十轮、石板生成均限定这些参与者。转化率分母为区间样本数。按日指标复用 [原日报](../deploy/gcp/TRIAL.md)。区间对比使用同长度前期，含今日时前期最后一天截到同一时刻，超出保留范围时不计算。
- 对话按玩家、访问、角色、北京自然日拆分，只计非空 reply。严格漏斗按 enter、同一访问同一角色的 opened、后续 reply 的时间顺序计算。相邻阶段转化按上一步人数计算，流失为人数差。独立统计只判断事件是否发生。对话平均值、中位数和分布只含有回复的段。仅聊一轮按区间总回复恰为一次的对话玩家计算。多角色指区间内至少两位有回复的角色。设备是输入类型。热力图统计上报次数。
- 角色打开和实际对话分别按该角色 opened 和 reply 去重，不要求同时存在。总轮数为 reply 条数。三轮及十轮分母为与该角色有回复的玩家。失败占比为 failure / (failure + reply)，事件可能漏报。变化为人数差或百分点差。低于 10 名对话玩家标记样本少。
- D1、D3、D7 统计各日参与者在指定日期再次进入的比例，区间按可观察人次加权。分组留存按近 30 天内首次观察到的 enter 分组。观察日未结束时显示待观察。
- 石板按生成、点击保存、点击系统分享和系统返回的玩家分别去重。后续转化要求同一人先生成再保存或分享，或先点击分享再返回。没有卡片 ID 和角色字段，不能确认实际保存、发布或截图。
- 首字来自有效 first_ms，分位数采用最近秩，HTTP 回退不补零。失败玩家占比按有失败的参与玩家除以参与者。帧率为首次连续前台漫游 5 秒的平均 FPS 样本，达标线 30。延迟低于 20 个样本和帧率低于 10 个样本应谨慎解读。
- 预算来自 daily.used / 10000000，默认上限 10 元，含预占。只读挂载整个账本目录以支持 WAL，读取失败时不补零。近 7 天与 30 天日均仅按有记录日计算，估算月耗为近 7 天日均乘 30。预算覆盖全部受管请求，不能推导单个玩家的精确成本。
- 单请求合并六页，同日期结果缓存 300 秒。刷新读取最新可用快照，不强制清缓存。头像菜单可开启每五分钟更新，隐藏标签暂停。为保证首次观测口径，缓存未命中时通过 at 索引读取 30 天白名单字段，单查询并发、5 秒超时，超过 60000 条拒绝输出不完整结果。接近上限时需先做分批预聚合或扩容。管理服务只返回汇总，不输出 actor、visit 或聊天内容。

## 生产准备与回退

以下为后续获准发布时的运维步骤。本地开发无需云权限。

1. 为管理员准备单独的受控 HTTPS 域名，DNS 指向现有 Caddy。使用 [Google 网页 OAuth 客户端](https://developers.google.com/identity/protocols/oauth2/web-server)，精确注册 `https://你的管理域名/admin/callback`。遵守 [Google 域名政策](https://developers.google.com/identity/protocols/oauth2/policies)，未验证共享 sslip.io 域名可用性。需要先从管理员本人经验证的 Google OIDC 身份确认稳定的 [sub](https://developers.google.com/identity/openid-connect/openid-connect)，禁止首个访问者自动认领。可额外指定邮箱，两者都要匹配。
2. 从仓库根目录构建 `docker build -f philoagents-admin/Dockerfile -t philoagents-admin:版本 .`。传递镜像到主机并保留前一版本。单独放置 deploy/compose.yaml 和由 deploy/admin.env.example 填写的 admin.env，限制文件权限 600。设置 ADMIN_IMAGE 为版本标签。禁止复用游戏或 MongoDB 管理员凭据。管理员登录使用服务端随机会话，空闲 30 分钟，最长 8 小时，单进程重启即失效。禁止记录 OAuth 回调的 URL 和请求头。
3. 在 philoagents 库中由数据库管理员专门创建只含以下权限的自定义角色，给独立账号仅分配此角色。ADMIN_MONGO_URI 通过内部 mongo:27017 指向该库，authSource=philoagents。不要授予全库 read 或写权限。确认 UID 10001 对只读挂载的账本目录有读取权限，不改原账本所有权。

```json
{"resource":{"db":"philoagents","collection":"trial_events"},"actions":["find"]}
```

4. 核对两个现有外部网络名称、磁盘与蓝绿切换期间剩余内存。独立目录运行 `docker compose --profile admin up -d analytics`，只启动本服务。检查容器健康、内存、内部只读权限和账本读取。服务限 0.4 核及 256 MiB，无公开端口。/healthz 仅供容器内部检查启动配置，不代表外部登录或数据源已实测。
5. 先确认游戏 Caddyfile 已含 `import /config/philo-admin/*.caddy`。这条可选导入由仓库模板随游戏发布保留，空目录不启用管理站。不要直接覆盖现有蓝绿 Caddyfile。将 deploy/admin.caddy.example 中域名换成管理域名，独立放入 Caddy 持久卷 /config/philo-admin/admin.caddy。备份原片段，在 Caddy 容器执行 `caddy validate --config /etc/caddy/Caddyfile` 后再 `caddy reload --config /etc/caddy/Caddyfile`。若校验失败立即恢复片段。避免与游戏发布同时操作。验证游戏两个入口、健康检查、WebSocket、管理页拒绝未登录及其他用户、本人登录和注销，再对照日报核对指标。
6. 停用时先将片段移出匹配目录，校验并热重载，随后只在独立目录运行 `docker compose --profile admin stop analytics`。回滚时恢复旧镜像标签与对应片段，重复检查。不要重启游戏或数据库。回滚到不含 import 的旧游戏版本会隐藏管理入口。

### 指定 Gmail 的首次绑定（可选）

已知 sub 时仍优先使用 ADMIN_GOOGLE_SUB。若仅知道本人的 Gmail，先填写唯一的 ADMIN_GOOGLE_EMAIL，保持 ADMIN_GOOGLE_SUB 为空。仅在首次部署时，由主机管理员在独立部署目录以排他创建方式写入 owner.binding，内容为 ASCII 的 UNBOUND 和一个 LF，属主 10001，权限 0600。使用 docker compose -f compose.yaml -f binding.yaml --profile admin 启动单个实例和单个 worker。首次登录须通过 Google 的签名、签发者、客户端、有效期、nonce 和已验证 Gmail 邮箱精确匹配，再将 sub 固定到该文件。文件损坏、缺失、邮箱不符或 sub 改变均拒绝。升级和回滚时保留原文件，不得重新初始化。该文件仅用于管理员身份，不授予对游戏存储的写权限。
