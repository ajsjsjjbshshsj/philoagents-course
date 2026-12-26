# 3D 人物的英文原文检索

12 位角色共用本地 BGE-M3 编码器。中文问题和英文片段都编码成 1024 维单位向量。玩家问题只在当前人物的英文片段里检索。自动检索和 LangGraph 工具每次各取至多两段。对白仍按玩家的语言生成。索引构建不调用 Qwen。

## 本地准备

在 `philoagents-api` 目录执行命令。通过环境变量或本地 `.env` 设置 `MONGO_URI` 与 `MONGO_DB_NAME`，确保指向本机游戏开发库。确保磁盘有约 3 GB 可用空间。已经在本地 Hugging Face 缓存中保存过完整 BGE-M3 的环境可跳过下载。

```powershell
uv run python -c "from huggingface_hub import snapshot_download; snapshot_download('BAAI/bge-m3',revision='5617a9f61b028005a4858fdac845db406aefb181',allow_patterns=['*.json','sentencepiece.bpe.model','pytorch_model.bin'],ignore_patterns=['onnx/*'],local_dir='.knowledge-cache/models/bge-m3')"
```

模型优先从 `.knowledge-cache/models/bge-m3` 加载。运行期限定本地模型。网页和模型缓存均排除在 Git 和 Docker 构建上下文之外。

## 原著、合著和扫描件

12 位人物的[原著与记述清单](../data/primary_works.json)与[通用网页清单](../data/portrait_sources.json)分开维护。运行同一个入库脚本即可。详见[凯恩斯和冯·诺依曼](primary_retrieval.md)及[其余十位人物的验证记录](classics_retrieval.md)。

- `edition: classic` 使用原典解析规则。HTML 的 `start` 和 `stop` 是匹配标题的正则表达式，保留起始章节，排除终止章节。MIT Classics 另按正文锚点提取。网页可能只提供部分章节。
- `limit` 设置每份来源的基础抽样数。超过该数量时在清洗后的片段序列中等距抽样，保留首尾。`include` 中的英文短语额外保留对应原文段落，忽略大小写，同一片段只保留一次。它仅影响入库选段，检索时不额外加分。删除上限可收录所有通过过滤的片段，重新运行对应人物的入库命令即可。
- `recorded: true` 标记对话记述与语录，入库时写入作者或译者信息并将 `primary` 设为假。旧通用清单里未分类的原文不计入新增原典命中数。

- `chapters` 选择 HTML 中的章节。`pages` 是从 1 开始的 PDF 文件页码闭区间，可能与纸本页码不同。合著者、译者和讲义整理者见 `authors`。按 `summary` 标记的二手摘要不计入一手资料。
- `pypdf` 提取有文本层的 PDF。扫描件用 `ocr` 标记版面。滑铁卢大学版本是左右交替的双页扫描，`facing` 会去掉相邻页。程序按 PDF 内容哈希及版面缓存识别结果，跳过页面平均识别置信度低于 80 的页。命中 OCR 片段时应回到原页核对公式和引文。
- 原文、扫描件和向量只在本地使用。更新前确认源站允许的用途。索引仅保存筛选后的片段，书名对应选章或选段。

首次重建扫描件或更换电脑时，先准备 Poppler 的 `pdftoppm` 命令，再在 `philoagents-api` 目录执行以下 PowerShell 命令。当前电脑的缓存已可用。模型和 OCR 工具都无需上传。

```powershell
uv sync --frozen
uv pip install --target .knowledge-cache/ocr "tesserocr==2.13.0" pillow
curl.exe -fLsS https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/eng.traineddata -o .knowledge-cache/ocr/eng.traineddata
$env:PYTHONPATH = "$PWD/.knowledge-cache/ocr;$env:PYTHONPATH"
uv run python tools/index_english.py von-neumann --dry-run
```

## 更新英文原文

```powershell
uv run python tools/index_english.py all --dry-run
uv run python tools/index_english.py all
uv run python tools/index_english.py marx --refresh
```

- `--dry-run` 抓取、清洗并统计片段数量，不写数据库。`--refresh` 重新请求源站。默认优先使用缓存 HTML。CPU 内存不足时可用 `--batch-size 2`。
- 配置文件为 [portrait_sources.json](../data/portrait_sources.json)。加入新来源前确认授权、人物归属和页面结构。支持允许抓取的 HTTPS 静态页面与清单中的 PDF，新增域名需登记到 [portrait_sources.py](../src/philoagents/application/data/portrait_sources.py) 中的 `HOSTS`。程序检查 robots.txt，尊重抓取间隔，拒绝重定向。抓取失败时已发布的清单仍可使用。
- 按章节聚合原文，单段最多 1100 字符，过长时优先在句末切分。保留标题、章节、原文和链接。跨主题文章的筛选见 [index_english.py](index_english.py) 的 `relevant`。资料包含英文百科、研究综述和著作英译本，不能把编者的陈述当成人物的原话。
- 原文和向量写到 `portrait_english`。按人物、模型、来源、章节与正文生成稳定 ID。中断后可重跑，完整向量会被复用。每个人物全部完成后替换 `portrait_english_active` 中该人物的清单。旧版本的片段不再召回，数据库保留这些片段便于重建。
- **完成后重启 API**。进程启动时把已发布的向量载入内存，在本地计算余弦相似度。没有对应索引或模型不可用时，角色仍可聊天，无法召回知识。原课程语料与中文摘要集合都不会参与 12 人的检索。

## 验证召回

```powershell
uv run python tools/check_english.py
uv run python tools/check_english.py --classics
uv run python tools/check_english.py --primary
uv run python tools/check_english.py --holdout
uv run python tools/check_english.py --speaker marx --query "每天上班都觉得自己只是个赚钱的工具，怎么办？"
```

[测试题](../data/english_queries.json)含 39 个中文问题。检查脚本按实际召回路径列出分数和章节。`match` 表示前两段里出现了预设英文词，仍需读原文判断是否回答了问题。`review` 表示没有召回或未发现预设词。另有[十人原典测试](../data/classics_queries.json)，每位 5 题。凯恩斯和冯·诺依曼的 24 题与 8 题分开统计，每题按前两段的正文检查。分数以余弦相似度为基础，同一人物的明确专名命中原文时额外加 0.12 分。部分相关概念另有较弱的 0.065 分加权。词表及匹配条件见 [english.py](../src/philoagents/application/rag/english.py)。专名匹配中“超人”在尼采名下匹配 `overman`。第一条取最高分。第二条有多个近似候选时，若另一个章节有至少三个片段集中在 0.015 分以内，则优先补充该章节的证据。可通过 `ENGLISH_MIN_SCORE` 调整最低分数，调参时同时测试无关闲聊。

---

## 旧版中文摘要工具（归档）

以下流程仅供单独维护原有中文资料，执行它不会改变当前游戏使用的英文索引。

在 `philoagents-api` 下运行。依赖由 `uv.lock` 管理。原始网页、模型输出和审核稿只保存在本地 `.knowledge-cache/`。归档中文资料位于 [portrait_knowledge.json](../src/philoagents/domain/portrait_knowledge.json)，按人物 ID 分组。

### 1. 选来源并抓取

```powershell
uv run python tools/build_portrait_knowledge.py discover Confucius
uv run python tools/build_portrait_knowledge.py fetch confucius
```

- `discover` 在斯坦福哲学百科目录按英文名找候选链接。人工确认主题、来源和使用权限后，将文章 URL 加到 [portrait_sources.json](../data/portrait_sources.json) 对应人物下。现有 12 位人物已配置起始链接。
- `fetch` 只抓配置里的 HTTPS HTML，遵守 robots.txt 和抓取间隔，拒绝重定向。新增域名需要在 [portrait_sources.py](../src/philoagents/application/data/portrait_sources.py) 的 `HOSTS` 中登记。当前适合英文静态文章，暂不解析 PDF 和需要 JavaScript 的页面。
- 首次下载后默认复用本地 HTML。加 `--refresh` 重新下载。清洗、去重及按章节分段后的结果在 `.knowledge-cache/confucius/chunks.json`，每段最多 2200 字符。

### 2. 限量提取和审核

在本地环境变量或 `.env` 中配置 `QWEN_API_KEY`、`QWEN_MODEL`、`QWEN_BASE_URL`。只有提取未缓存的片段才需要调用对话模型。选定的网页正文会发往配置的模型服务，可能产生费用。

```powershell
uv run python tools/build_portrait_knowledge.py extract confucius --start 0 --limit 1
```

- 起始下标从 0 开始，默认只处理 1 段。每个新片段调用一次，每段最多生成 2 条。下一批可用 `--start 1 --limit 5`。同一人物、模型名、提示词和片段会复用结果，重复运行保留已编辑的草稿。
- 打开终端输出的 `draft-*.json`。按 `chunk_id` 在 `chunks.json` 找上下文，核对中文概括、归属、时间和限定语。程序检查英文摘录是否出现在原文，仍需人工判断原文能否支持整条概括。删除不合格或同义重复的条目，保留 `speaker`、`chunk_id` 和 `source`。
- 模型返回的 JSON 校验失败时，根据报错路径核对 `results/` 下的缓存。可修正或移除错误候选后重跑，删除对应的结果缓存并重新提取会再次计费。来源更新导致旧片段失效时重新提取并审核。

### 3. 发布已核对的内容

把下方示例文件名换成上一步审核过的实际路径。发布会修改工作区文件，建议一次只运行一个发布进程。

```powershell
uv run python tools/build_portrait_knowledge.py publish confucius .knowledge-cache/confucius/draft-已审核文件名.json
git diff -- src/philoagents/domain/portrait_knowledge.json
```

发布前检查来源、证据和格式，按同人物关键词集合及文本相似度去重，追加中文知识、出处、章节与标识。英文摘录留在本地草稿。更正已发布条目时直接编辑正式 JSON 并保留 `note_id`。未跟踪的正式文件请直接打开检查。

### 4. 同步本地 MongoDB

先核对 `MONGO_URI` 和 `MONGO_DB_NAME` 指向预期的本地库，并将 `BAAI/bge-small-zh-v1.5` 放进本地模型缓存。

```powershell
uv run python tools/seed_portrait_knowledge.py
```

也可以在上一步发布命令末尾加 `--seed`。它先保存正式文件，再同步整个角色清单中新增或变化的条目。同步失败时可单独重跑。旧记录不会被删除，检索时仅使用与正式文件匹配的向量。当前 3D 游戏不读取这个集合。
