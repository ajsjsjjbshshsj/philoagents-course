# 十位人物的英文原典检索复测

本机 MongoDB 使用 BGE-M3 的 1024 维向量，按人物独立取前两段。扩充前后均使用[同一套中文问题](../data/classics_queries.json)与同一检索逻辑。每题只检查两段正文中是否出现预设英文词，标题和作者不参与匹配。题目与选材相关，不能据此推断实际玩家问题的准确率。

来源按 URL 计，同一部书的不同章节可能各有一个页面。新增材料包括原著、合著、英译本，以及单独标记的对话和语录记述。表中最后一列只要求返回至少一段新增材料，无需同时命中关键词。

| 人物 | 新来源 | 新增片段 | 生效片段 | 关键词命中（前 → 后） | 召回新增材料 |
|---|---:|---:|---:|---:|---:|
| 苏格拉底 | 5 | 109 | 350 | 5/5 → 5/5 | 4/5 |
| 柏拉图 | 4 | 96 | 371 | 4/5 → 5/5 | 3/5 |
| 亚里士多德 | 6 | 96 | 218 | 5/5 → 5/5 | 4/5 |
| 孔子 | 1 | 96 | 174 | 3/5 → 5/5 | 4/5 |
| 牛顿 | 3 | 162 | 331 | 3/5 → 5/5 | 5/5 |
| 黑格尔 | 7 | 120 | 276 | 3/5 → 5/5 | 5/5 |
| 马克思 | 7 | 101 | 280 | 4/5 → 5/5 | 4/5 |
| 尼采 | 3 | 211 | 365 | 5/5 → 5/5 | 2/5 |
| 图灵 | 3 | 114 | 186 | 4/5 → 5/5 | 5/5 |
| 康德 | 3 | 106 | 252 | 4/5 → 5/5 | 2/5 |
| 合计 | 42 | 1211 | 2803 | 40/50 → 50/50 | 38/50 |

## 复核说明

- 扩充前 40/50。首轮等距抽样后 50/50，其中 36 题召回新增段落。补选并调整词表后为 50/50 和 38/50。题目用于选段和调整词表，属于回归测试。没有按原著身份加分。
- 第 18 题首轮仅匹配 yourself，最终第二条为《论语》卫灵公篇对推己及人的回答。第 20 题第二条来自为政篇，比较刑罚和德性。第 24 题第二条为《光学》公理部分对反射角和入射角的比较。第 28 题第二条讨论理性支配历史。
- 柏拉图和色诺芬对苏格拉底的记述、理雅各英译《论语》单独标记，共 205 段。其余 1,006 段含合著、讲演和英译。网页可能只有节选，扫描件引文需核对原页。
- 通用题 38/39，凯恩斯和冯·诺依曼专项 23/24，另测口语题 7/8。通用题中苦行一度偏题，补入 ascetic 后同时返回斯坦福哲学百科及《道德谱系》。第 11 题问上班像赚钱工具，返回《资本论》和《共产党宣言》中的劳动与资本段落，未直接命中异化。另两组的未命中题见[之前的记录](primary_retrieval.md)。
- 121 个问题均检查了人物隔离。每人另测四种寒暄或重复请求，均没有返回文章。未评估生成模型最终对白。

## 逐题来源

从 philoagents-api 目录运行 `uv run python tools/check_english.py --classics`。查看原文可加 `--speaker newton --query "为什么会出现彩虹？"`。详见[本地操作文档](portrait_knowledge.md)和[来源清单](../data/primary_works.json)。

| 序号 | 人物 | 提问 | 前 → 后 | 复测前两条来源 |
|---:|---|---|---|---|
| 1 | 苏格拉底 | 勇敢是站在原地不后退吗？ | ✓ → ✓ | 原有 [Plato’s Shorter Ethical Works](https://plato.stanford.edu/entries/plato-ethics-shorter/)<br>新增 [Laches](https://classics.mit.edu/Plato/laches.html) |
| 2 | 苏格拉底 | 虔诚是因为神喜欢它吗？ | ✓ → ✓ | 新增 [Euthyphro](https://classics.mit.edu/Plato/euthyfro.html)<br>新增 [Euthyphro](https://classics.mit.edu/Plato/euthyfro.html) |
| 3 | 苏格拉底 | 人能学会美德吗？ | ✓ → ✓ | 新增 [Meno](https://classics.mit.edu/Plato/meno.html)<br>新增 [Meno](https://classics.mit.edu/Plato/meno.html) |
| 4 | 苏格拉底 | 害怕死亡是不是自以为知道？ | ✓ → ✓ | 原有 [The Internet Classics Archive ／ Apology by Plato](https://classics.mit.edu/Plato/apology.html)<br>新增 [Laches](https://classics.mit.edu/Plato/laches.html) |
| 5 | 苏格拉底 | 受到不公正对待可以报复吗？ | ✓ → ✓ | 原有 [The Internet Classics Archive ／ Crito by Plato](https://classics.mit.edu/Plato/crito.html)<br>原有 [The Internet Classics Archive ／ Crito by Plato](https://classics.mit.edu/Plato/crito.html) |
| 6 | 柏拉图 | 爱是想拥有自己缺少的东西吗？ | ✓ → ✓ | 新增 [Symposium](https://classics.mit.edu/Plato/symposium.html)<br>新增 [Symposium](https://classics.mit.edu/Plato/symposium.html) |
| 7 | 柏拉图 | 为什么学习也可能是回忆？ | — → ✓ | 新增 [Phaedo](https://classics.mit.edu/Plato/phaedo.html)<br>新增 [Phaedo](https://classics.mit.edu/Plato/phaedo.html) |
| 8 | 柏拉图 | 灵魂能脱离身体存在吗？ | ✓ → ✓ | 新增 [Phaedo](https://classics.mit.edu/Plato/phaedo.html)<br>新增 [Phaedo](https://classics.mit.edu/Plato/phaedo.html) |
| 9 | 柏拉图 | 洞穴里的人为什么把影子当现实？ | ✓ → ✓ | 原有 [The Internet Classics Archive ／ The Republic by Plato](https://classics.mit.edu/Plato/republic.8.vii.html)<br>原有 [The Internet Classics Archive ／ The Republic by Plato](https://classics.mit.edu/Plato/republic.8.vii.html) |
| 10 | 柏拉图 | 哲学家为什么要治理城邦？ | ✓ → ✓ | 原有 [Plato’s Ethics and Politics in The Republic](https://plato.stanford.edu/entries/plato-ethics-politics/)<br>原有 [Plato’s Ethics and Politics in The Republic](https://plato.stanford.edu/entries/plato-ethics-politics/) |
| 11 | 亚里士多德 | 人怎样养成好品格？ | ✓ → ✓ | 原有 [Aristotle’s Ethics](https://plato.stanford.edu/entries/aristotle-ethics/)<br>原有 [Aristotle’s Ethics](https://plato.stanford.edu/entries/aristotle-ethics/) |
| 12 | 亚里士多德 | 友谊是不是有好几种？ | ✓ → ✓ | 新增 [Nicomachean Ethics VIII](https://classics.mit.edu/Aristotle/nicomachaen.8.viii.html)<br>原有 [Aristotle’s Ethics](https://plato.stanford.edu/entries/aristotle-ethics/) |
| 13 | 亚里士多德 | 人为什么是政治动物？ | ✓ → ✓ | 新增 [Politics I](https://classics.mit.edu/Aristotle/politics.1.one.html)<br>新增 [Politics I](https://classics.mit.edu/Aristotle/politics.1.one.html) |
| 14 | 亚里士多德 | 幸福是活动还是拥有某种东西？ | ✓ → ✓ | 新增 [Nicomachean Ethics I](https://classics.mit.edu/Aristotle/nicomachaen.1.i.html)<br>新增 [Nicomachean Ethics I](https://classics.mit.edu/Aristotle/nicomachaen.1.i.html) |
| 15 | 亚里士多德 | 悲剧为什么让人同情又害怕？ | ✓ → ✓ | 新增 [Poetics](https://classics.mit.edu/Aristotle/poetics.1.1.html)<br>新增 [Nicomachean Ethics II](https://classics.mit.edu/Aristotle/nicomachaen.2.ii.html) |
| 16 | 孔子 | 学过的知识要经常练习吗？ | ✓ → ✓ | 新增 [Analects](https://www.gutenberg.org/cache/epub/3330/pg3330-images.html)<br>新增 [Analects](https://www.gutenberg.org/cache/epub/3330/pg3330-images.html) |
| 17 | 孔子 | 君子和小人怎么看利益？ | ✓ → ✓ | 原有 [Confucius](https://plato.stanford.edu/entries/confucius/)<br>新增 [Analects](https://www.gutenberg.org/cache/epub/3330/pg3330-images.html) |
| 18 | 孔子 | 我不想要的能强加给别人吗？ | — → ✓ | 新增 [Analects](https://www.gutenberg.org/cache/epub/3330/pg3330-images.html)<br>新增 [Analects](https://www.gutenberg.org/cache/epub/3330/pg3330-images.html) |
| 19 | 孔子 | 照顾父母就算孝顺吗？ | ✓ → ✓ | 原有 [Confucius](https://plato.stanford.edu/entries/confucius/)<br>原有 [Confucius](https://plato.stanford.edu/entries/confucius/) |
| 20 | 孔子 | 靠刑罚能让百姓知耻吗？ | — → ✓ | 新增 [Analects](https://www.gutenberg.org/cache/epub/3330/pg3330-images.html)<br>新增 [Analects](https://www.gutenberg.org/cache/epub/3330/pg3330-images.html) |
| 21 | 牛顿 | 白光穿过棱镜为什么有彩色？ | ✓ → ✓ | 新增 [Opticks](https://www.gutenberg.org/cache/epub/33504/pg33504-images.html)<br>原有 [Newton’s Philosophy](https://plato.stanford.edu/entries/newton-philosophy/) |
| 22 | 牛顿 | 不同颜色的光折射程度一样吗？ | ✓ → ✓ | 新增 [Opticks](https://www.gutenberg.org/cache/epub/33504/pg33504-images.html)<br>原有 [Newton’s Philosophy](https://plato.stanford.edu/entries/newton-philosophy/) |
| 23 | 牛顿 | 为什么会出现彩虹？ | — → ✓ | 新增 [Opticks](https://www.gutenberg.org/cache/epub/33504/pg33504-images.html)<br>新增 [Opticks](https://www.gutenberg.org/cache/epub/33504/pg33504-images.html) |
| 24 | 牛顿 | 光反射时角度怎样变化？ | — → ✓ | 新增 [Opticks](https://www.gutenberg.org/cache/epub/33504/pg33504-images.html)<br>新增 [Opticks](https://www.gutenberg.org/cache/epub/33504/pg33504-images.html) |
| 25 | 牛顿 | 物体不受外力会停下来吗？ | ✓ → ✓ | 新增 [Principia — Definitions, Laws and Scholium](https://www.marxists.org/reference/subject/philosophy/works/en/newton.htm)<br>新增 [Principia — Definitions, Laws and Scholium](https://www.marxists.org/reference/subject/philosophy/works/en/newton.htm) |
| 26 | 黑格尔 | 主人为什么需要奴隶的承认？ | ✓ → ✓ | 新增 [Phenomenology of Spirit — Lordship and Bondage](https://www.marxists.org/reference/archive/hegel/works/ph/phba.htm)<br>新增 [Phenomenology of Spirit — Lordship and Bondage](https://www.marxists.org/reference/archive/hegel/works/ph/phba.htm) |
| 27 | 黑格尔 | 历史和自由有什么关系？ | — → ✓ | 新增 [Lectures on the Philosophy of History — Introduction](https://www.marxists.org/reference/archive/hegel/works/hi/introduction.htm)<br>新增 [Lectures on the Philosophy of History — Introduction](https://www.marxists.org/reference/archive/hegel/works/hi/introduction.htm) |
| 28 | 黑格尔 | 理性如何支配世界？ | — → ✓ | 新增 [Lectures on the Philosophy of History — Introduction](https://www.marxists.org/reference/archive/hegel/works/hi/introduction.htm)<br>新增 [Lectures on the Philosophy of History — Introduction](https://www.marxists.org/reference/archive/hegel/works/hi/introduction.htm) |
| 29 | 黑格尔 | 国家和家庭有什么不同？ | ✓ → ✓ | 新增 [Philosophy of Right — Family](https://www.marxists.org/reference/archive/hegel/works/pr/prfamily.htm)<br>新增 [Philosophy of Right — Family](https://www.marxists.org/reference/archive/hegel/works/pr/prfamily.htm) |
| 30 | 黑格尔 | 意识如何认识自己？ | ✓ → ✓ | 新增 [Phenomenology of Spirit — Lordship and Bondage](https://www.marxists.org/reference/archive/hegel/works/ph/phba.htm)<br>原有 [Georg Wilhelm Friedrich Hegel](https://plato.stanford.edu/entries/hegel/) |
| 31 | 马克思 | 工资是劳动的价格吗？ | ✓ → ✓ | 新增 [Wage Labour and Capital II](https://www.marxists.org/archive/marx/works/1847/wage-labour/ch02.htm)<br>新增 [Wage Labour and Capital II](https://www.marxists.org/archive/marx/works/1847/wage-labour/ch02.htm) |
| 32 | 马克思 | 劳动者为什么觉得产品不属于自己？ | ✓ → ✓ | 原有 [Estranged Labour, Marx, 1844](https://www.marxists.org/archive/marx/works/1844/manuscripts/labour.htm)<br>原有 [Estranged Labour, Marx, 1844](https://www.marxists.org/archive/marx/works/1844/manuscripts/labour.htm) |
| 33 | 马克思 | 工人为什么要限制工作日？ | ✓ → ✓ | 新增 [Capital I — The Working Day](https://www.marxists.org/archive/marx/works/1867-c1/ch10.htm)<br>新增 [Capital I — The Working Day](https://www.marxists.org/archive/marx/works/1867-c1/ch10.htm) |
| 34 | 马克思 | 阶级斗争和历史有什么关系？ | ✓ → ✓ | 新增 [Manifesto of the Communist Party II](https://www.marxists.org/archive/marx/works/1848/communist-manifesto/ch02.htm)<br>新增 [Manifesto of the Communist Party I](https://www.marxists.org/archive/marx/works/1848/communist-manifesto/ch01.htm) |
| 35 | 马克思 | 哲学家应该解释世界还是改变世界？ | — → ✓ | 新增 [Theses on Feuerbach](https://www.marxists.org/archive/marx/works/1845/theses/theses.htm)<br>新增 [Theses on Feuerbach](https://www.marxists.org/archive/marx/works/1845/theses/theses.htm) |
| 36 | 尼采 | 永恒轮回意味着什么？ | ✓ → ✓ | 原有 [Friedrich Nietzsche](https://plato.stanford.edu/entries/nietzsche/)<br>原有 [Friedrich Nietzsche](https://plato.stanford.edu/entries/nietzsche/) |
| 37 | 尼采 | 为什么要重估道德价值？ | ✓ → ✓ | 新增 [On the Genealogy of Morals](https://www.gutenberg.org/cache/epub/52319/pg52319-images.html)<br>原有 [Friedrich Nietzsche](https://plato.stanford.edu/entries/nietzsche/) |
| 38 | 尼采 | 怨恨是怎么影响道德的？ | ✓ → ✓ | 原有 [Friedrich Nietzsche](https://plato.stanford.edu/entries/nietzsche/)<br>原有 [Friedrich Nietzsche](https://plato.stanford.edu/entries/nietzsche/) |
| 39 | 尼采 | 你说的超人是什么意思？ | ✓ → ✓ | 新增 [Thus Spake Zarathustra](https://www.gutenberg.org/cache/epub/1998/pg1998-images.html)<br>新增 [Thus Spake Zarathustra](https://www.gutenberg.org/cache/epub/1998/pg1998-images.html) |
| 40 | 尼采 | 为什么要谈权力意志？ | ✓ → ✓ | 原有 [Friedrich Nietzsche](https://plato.stanford.edu/entries/nietzsche/)<br>原有 [Friedrich Nietzsche](https://plato.stanford.edu/entries/nietzsche/) |
| 41 | 图灵 | 机器能思考吗？ | ✓ → ✓ | 新增 [Computing Machinery and Intelligence p. 1](https://courses.csail.mit.edu/6.803/pdf/turing.pdf)<br>新增 [Computing Machinery and Intelligence p. 9](https://courses.csail.mit.edu/6.803/pdf/turing.pdf) |
| 42 | 图灵 | 模仿游戏里谁来当裁判？ | ✓ → ✓ | 原有 [Alan Turing](https://plato.stanford.edu/entries/turing/)<br>新增 [Computing Machinery and Intelligence p. 3](https://courses.csail.mit.edu/6.803/pdf/turing.pdf) |
| 43 | 图灵 | 机器能否像孩子一样从教育中学习？ | ✓ → ✓ | 新增 [Computing Machinery and Intelligence p. 22](https://courses.csail.mit.edu/6.803/pdf/turing.pdf)<br>新增 [Computing Machinery and Intelligence p. 24](https://courses.csail.mit.edu/6.803/pdf/turing.pdf) |
| 44 | 图灵 | 通用机器能模拟其他机器吗？ | ✓ → ✓ | 新增 [Intelligent Machinery p. 6](https://people.csail.mit.edu/brooks/idocs/IntelligentMachinery.pdf)<br>新增 [Computing Machinery and Intelligence p. 8](https://courses.csail.mit.edu/6.803/pdf/turing.pdf) |
| 45 | 图灵 | 机器能不能做出程序员没预料的事？ | — → ✓ | 新增 [Computing Machinery and Intelligence p. 16](https://courses.csail.mit.edu/6.803/pdf/turing.pdf)<br>原有 [Alan Turing](https://plato.stanford.edu/entries/turing/) |
| 46 | 康德 | 善良意志为什么有价值？ | ✓ → ✓ | 原有 [Kant’s Moral Philosophy](https://plato.stanford.edu/entries/kant-moral/)<br>新增 [Fundamental Principles of the Metaphysic of Morals](https://www.gutenberg.org/cache/epub/5682/pg5682-images.html) |
| 47 | 康德 | 出于责任和符合责任有什么差别？ | ✓ → ✓ | 原有 [Kant’s Moral Philosophy](https://plato.stanford.edu/entries/kant-moral/)<br>原有 [Kant’s Moral Philosophy](https://plato.stanford.edu/entries/kant-moral/) |
| 48 | 康德 | 人可以只被当成工具吗？ | ✓ → ✓ | 原有 [Kant’s Moral Philosophy](https://plato.stanford.edu/entries/kant-moral/)<br>原有 [Kant’s Moral Philosophy](https://plato.stanford.edu/entries/kant-moral/) |
| 49 | 康德 | 人人都说谎的规则能成立吗？ | ✓ → ✓ | 原有 [Kant’s Moral Philosophy](https://plato.stanford.edu/entries/kant-moral/)<br>原有 [Kant’s Moral Philosophy](https://plato.stanford.edu/entries/kant-moral/) |
| 50 | 康德 | 永久和平需要什么条件？ | — → ✓ | 新增 [Perpetual Peace](https://www.gutenberg.org/cache/epub/50922/pg50922-images.html)<br>新增 [Perpetual Peace](https://www.gutenberg.org/cache/epub/50922/pg50922-images.html) |
