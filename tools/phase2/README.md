# 第二阶段本地验证

从仓库根目录运行。需要 Docker、Node、Chrome、装好 API 依赖的 Python 环境和已安装依赖的 UI。离线验证只使用回环地址，文末真实模型模式另需百炼 API。MongoDB 为临时容器，停止后数据丢失。请勿填写真实个人资料。

```powershell
docker run --rm -d --name philo-phase2-local-test -p 127.0.0.1:27962:27017 --memory=700m mongo:7.0.48 mongod --wiredTigerCacheSizeGB 0.25
$env:PHILOAGENTS_ANALYTICS='1'
npm.cmd --prefix philoagents-ui run build-nolog
$env:PYTHONPATH=(Resolve-Path philoagents-api/src)
$env:PYTHONUTF8='1'
python tools/phase2/sandbox.py
```

浏览器访问 [本地 3D 入口](http://127.0.0.1:18962/3d.html)。固定模拟回复用于稳定复现问题提取。走真实会话、LangGraph、MongoDB 和 WebSocket，不调用远程聊天或向量模型。测试库没有知识索引，健康检查会显示检索降级。

在另一终端运行以下命令，NODE_PATH 指向已安装 playwright-core 的 node_modules 目录。可选环境变量 PHASE2_SCREEN 指定札记截图文件路径。

```powershell
$env:NODE_PATH=(Resolve-Path philoagents-admin/web/node_modules)
node tools/phase2/check.cjs
node tools/phase2/reliability.cjs
node tools/phase2/responsiveness.cjs
node tools/phase2/quality-switch.cjs
node tools/phase2/visitors.cjs
$env:MONGO_URI='mongodb://127.0.0.1:27962/?directConnection=true'
$env:MONGO_DB_NAME='phase2_local'
$env:PYTHONPATH=(Resolve-Path philoagents-api/src)
python -m philoagents.infrastructure.trial_report ([datetime]::UtcNow.AddHours(8).ToString('yyyy-MM-dd'))
```

脚本验证统计拒绝与授权、过期会话续期、札记增删改、重开、未完问题、十轮回复、关系升级、1080×1440 图片下载、模拟 Web Share 和另一位哲学家的 HTTP 对话。Web Share 用桩函数代替，不会对外分享。报表中检查 ten_turns、card、save_click 和 share_resolved。模拟跨日和记忆注入由 philoagents-api/tests/test_companions.py 验证。

后四个脚本分别验证画质与断线恢复、强制 SwiftShader 的自动画质与输入响应、两轮手动画质切换、十二位角色的交互回归。quality-switch.cjs 的三列计时分别为点击选择器、关闭下拉并选档、从点击开始到选档后观察到两次绘制的总耗时。visitors.cjs 使用模拟书目检查资料的展示，真实检索需另测。计时单位为毫秒，包含浏览器等待控件可操作的时间。记录同机多次结果，单独比较走近、聚焦、输入和开关面板。对话期间绘制帧数应保持不变。模拟慢帧、后台切换、图片失败和断线只影响本地测试页面。浏览器视口切换不代表手机真机验收。

## 资料检查

十二位角色的对话生成总时限为 35 秒，首次回答限 18 秒，纠偏或工具返回后的回答限 12 秒。超时返回临时提示，保留输入，不自动重发。计时指服务端生成阶段，浏览器操作、传输和存储还有额外耗时。回包 timing.attempts 中的 phase 区分 initial、revision、after_tool，status 标明模型返回、草稿被拒、超时、出错或中断。returned 表示收到模型输出，保存以 kind 为准。失败回执保留计时和已有的公开书目，不含失败草稿和玩家消息。旧回执可能没有这些字段。

reliability.cjs 另用模拟选词事件及高度 160 像素、向下平移 48 像素的可见视口验证选词不误发，输入框和发送按钮仍可用。真机另测软键盘、选词、旋转和关闭键盘后的布局。

visitors.cjs 用模拟书目检查旧记录和不安全链接，用冯·诺依曼的混合策略问题检查真实导读、出处链接和文字。沙箱不调用向量检索或真实聊天模型。API 的 test_grounding.py 另测换一种问法、闲聊不匹配、角色隔离和工具追加检索后的上下文。

readings.py 中的编者导读按当前角色和主题选取，记录为带 summary 的书目。英文检索按语义和不同概念的命中数排序，检索时尽量去掉末尾索要书目的格式要求，玩家原文完整传给对话模型。百科与讲义属于解读。历史面板可展开「本轮检索资料」，同一书目在界面合并，原始片段编号仍分别保留。旧对话不追补来源。导读不需要重建索引，修改时请核对原作或明确标注二手来源，并增加相近问题和不匹配问题的测试。

对明确索要依据的独立知识题，在本轮模型提示里略去开场白、旧对话、摘要和私人札记，保留原有存档。指向上文的追问应继续带入对应对话。已有材料时用较低温度直接答复。正式站可从 /health 的 revision 核对部署提交。对新对话，将 sources 中的 passage 对应到同一角色的原文或解读片段，按原始 text 的 UTF-8 字节计算 SHA256 与 textSHA256 比较，不转换换行或空格。散列一致只能验证该段正文。

实测时分别核对回包和历史中的 sources、片段正文与导读、回答与出处。检索成功不能证明模型正确使用了资料。应另选未经导读覆盖的问题检查泛化，单独记录未能验证的结论。

仅对命中导读的问答，服务端检查完整回复后才发出正文。若检测到已知错误或破损文字，首稿不展示、不进记忆。可以利用本轮第二次模型调用，根据原资料和受控的检查原因重新作答一次，不重发玩家消息，不重复检索。已调用工具的后续回复无额外纠偏机会。两稿均未通过时，返回 unconfirmed_source 临时提示和编者导读，不保存为正式问答，不推进关系。模型异常、超时和额度不足不触发纠偏。成功回包中的 timing.model_calls 包含纠偏或工具后续调用。规则有漏报和误报的可能，评测应分别记录首稿、纠偏、临时提示和人工核实结果。

《论语·为政》部分短章使用 english.py 中的中文原文索引，按章号或主题匹配，未命中时仍走英文检索。原文记录有 passage 和 textSHA256，无 summary。核对时从 _originals 取得相同编号的正文。英文库下次构建时保留学与思所在段。通用机相关问题在同一角色的英文库内优先检索提及模拟、指令表或操作规则的段落。

## 存储和规则

- 3D 界面为每个浏览器生成独立随机标识。后端用玩家、角色和标识的组合摘要访问 companion_profiles。换浏览器或清除站点存储后，可用可选恢复码接续同一玩家与札记标识；不生成恢复码时行为与原来相同。旧版接口可不传标识。跨标签页写入以 revision 检查冲突。
- 札记引用默认关闭。每人每角色最多 5 条，每条 120 字符，按相关词或明确回忆请求最多选 2 条。札记不进公共知识库、统计事件或图消息列表。开启后，选中的内容随对话发给模型。删除札记不会清除过去的对白和摘要。重置对话图与清空札记相互独立。
- 关系由后端在成功保存后计算。有效内容、观点、带理由的反驳分别计 1、2、3 分，取最高。按北京时间每角色每天 24 分封顶，最近 32 个已计分内容指纹去重。规则是启发式，不能判断事实真伪或识别所有粘贴内容。0、20、50、100、200 分分别对应陌生人、相识、熟人、知己、思想同伴，逐级增加可选话题。玩家表达观点时，按阶段侧重澄清、交换选择、构造反例、袒露两难和共同修改主张。
- 日常回复目标为一两句。明确换话题或提出独立问题时，只在本轮提示中省略旧对话和摘要。追问、回忆和续聊保留原上下文。
- 从第三个获分回合起，优先选取本轮对白中的完整问句。第四个获分回合起，即使整轮都是陈述句，也可在札记中看到标为「留给自己的问题」的备选题。它由本地规则按话题匹配，不会插入哲学家对白。主动询问记忆时不出题。选择「今天略过」后按北京时间当日不再提示。每角色每天最多保存一次，保留一条，次日重新对话时提示。玩家选择「接着聊」后保留输入框中预填的引文并补上回答，成功发送才消除。也可直接放下。未完问题独立于札记引用开关，清空札记会一并清除问题，保留关系。
- 关闭时先在服务终端按 Ctrl+C，确认不再需要临时数据后运行 `docker stop philo-phase2-local-test`。

## 本机真实模型预览

与模拟服务共用 18962 端口，一次只启动一个。沿用上面的前端构建和临时 MongoDB，数据库名为 phase2_live。运行下列命令前请确认已安装本地向量模型依赖、备有英文索引预览容器和 BGE-M3 缓存。示例路径对应本机的多个 Windows 工作树。其他环境需替换虚拟环境、模型缓存、配置文件和账本路径，账本请放在仓库以外。

```powershell
docker start philo-english-preview
$env:PYTHONPATH = (Resolve-Path philoagents-api/src)
$env:PYTHONUTF8 = '1'
$env:PHASE2_ENV = (Resolve-Path ../philoagents-course/philoagents-api/.env)
$env:PHASE2_CACHE = (Resolve-Path ../philoagents-socrates-3d/philoagents-api/.knowledge-cache)
$env:PHASE2_LEDGER = Join-Path (Resolve-Path ../.socrates-3d-checks) 'phase2-live.sqlite3'
$py = (Resolve-Path ../philoagents-course/philoagents-api/.venv/Scripts/python.exe)
& $py tools/phase2/copy_index.py
if ($LASTEXITCODE -eq 0) { & $py tools/phase2/live.py }
```

copy_index.py 只从回环地址 37242 上的 socrates3d_preview 复制生效的英文文献、向量及清单到 27962，不接触旧对话。服务启动时用“德尔斐的神谕”预热本地检索。检查 /health 返回 local、12 和 ready，再打开 3D 入口，确认按钮显示“真实对话”。

Qwen 通过百炼 API 调用，会收到模型上下文，包括相关文献、对话和允许引用的札记。仅使用测试资料。密钥从 PHASE2_ENV 指向的文件读取，前端不需要密钥。试玩服务单独使用本机 SQLite 账本，每个北京时间自然日按项目费率限制 1 元，未计入生产服务器账本。预览期间页面保持本机可用，结束请在终端按 Ctrl+C。离线脚本 check.cjs 会在付费预览页面拒绝执行。
