# 凯恩斯和冯·诺依曼的检索复测

## 范围与口径

本机使用 BGE-M3，按人物独立取前两段。扩充前后使用同一份[固定题](../data/primary_queries.json)，随后另测[八道口语题](../data/primary_holdout.json)。固定题参与了选材和检索调优。差值包含原文扩充与中英术语加权两方面的变化，无法据此区分两者各自的贡献。

“命中”表示两段正文中至少一段出现预设英文词。书名、章节标题和作者字段不计入匹配。“原文”包含作者本人的著作、合著、演讲整理及英译选段。“参考”包含综述和他人撰写的摘要。这些数字衡量检索覆盖，不能作为模型回答准确率。

| 人物 | 原有片段 | 生效片段 | 一手选段 | 固定题关键词命中（前 → 后） | 前两段含一手材料 |
|---|---:|---:|---:|---:|---:|
| 凯恩斯 | 6 | 1,068 | 1,062 | 2/12 → 11/12 | 12/12 |
| 冯·诺依曼 | 24 | 372 | 343 | 5/12 → 12/12 | 10/12 |

凯恩斯的 16 个作品或文章标题中，《通论》按 15 章计作一部。冯·诺依曼新增 9 个一手标题。随机数报告的 5 段来自 George E. Forsythe 撰写的摘要，单独归入参考。32 道题均返回了资料。新题有 7/8 命中预设词，8/8 召回至少一段一手材料。

## 需要人工复核的地方

- 第 4 题召回《通论》第 8 章，其中直接说明收入增加后与消费之间的差距可能扩大。正文没有出现测试规则要求的短语。
- 第 17 题的前两条来自斯坦福哲学百科。第 22 题只召回随机数报告摘要。两题均命中主题词，但不能当作作者原话。
- 第 26 题问固定年金受物价上涨的影响。两段都偏向工资和出口价格，未直接回答固定年金问题。
- 数学公式和扫描件 OCR 仍可能有误，尤其是博弈论手稿的上下标。请按下面的链接核对原文。原文段落不随仓库分发。

复现方法见[知识库操作说明](portrait_knowledge.md)。两组问题分别使用 --primary 和 --holdout。下面列表保留来源与页码，方便复核。

## 逐题记录


### 凯恩斯

|题号|中文问题|扩充前|扩充后|首段|第二段|
|---|---|---|---|---|---|
| 1 | 所有人一起少花钱，大家就能一起多存钱吗？ | 命中 | 命中 | [Saving and Spending](https://www.economicsnetwork.ac.uk/archive/keynes_persuasion/Saving_and_Spending.htm) · 原文 | [Wait, Is Saving Good or Bad? The Paradox of Thrift](https://www.stlouisfed.org/publications/page-one-economics/2012/05/01/wait-is-saving-good-or-bad-the-paradox-of-thrift) · 参考 |
| 2 | 为什么商品卖不出去，企业就不愿意多雇人？ | 命中 | 命中 | [The Great Slump of 1930](https://www.economicsnetwork.ac.uk/archive/keynes_persuasion/The_Great_Slump_of_1930.htm) · 原文 | [A Programme of Expansion](https://www.economicsnetwork.ac.uk/archive/keynes_persuasion/A_Programme_of_Expansion.htm) · 原文 |
| 3 | 政府出钱修路，为什么能带动更多人找到工作？ | 未召回 | 命中 | [Chapter 10. The Marginal Propensity to Consume and the Multiplier](https://www.marxists.org/reference/subject/economics/keynes/general-theory/ch10.htm) · 原文 | [An Open Letter to President Roosevelt (PDF 3)](https://tsd.naomiklein.org/files/resources/pdfs/keynes-roosevelt-1933.pdf#page=3) · 原文 |
| 4 | 收入多了一千块，为什么一般不会全花掉？ | 无匹配词 | 无匹配词 | [Chapter 8. The Propensity to Consume: I. The Objective Factors](https://www.marxists.org/reference/subject/economics/keynes/general-theory/ch08.htm) · 原文 | [Chapter 10. The Marginal Propensity to Consume and the Multiplier](https://www.marxists.org/reference/subject/economics/keynes/general-theory/ch10.htm) · 原文 |
| 5 | 人们为什么宁愿把现金放在手里，也不买有利息的债券？ | 无匹配词 | 命中 | [Chapter 15. The Psychological and Business Incentives To Liquidity](https://www.marxists.org/reference/subject/economics/keynes/general-theory/ch15.htm) · 原文 | [Chapter 13. The General Theory of the Rate of Interest](https://www.marxists.org/reference/subject/economics/keynes/general-theory/ch13.htm) · 原文 |
| 6 | 股票投资为什么像选美比赛，要猜别人喜欢谁？ | 无匹配词 | 命中 | [Chapter 12. The State of Long-Term Expectation](https://www.marxists.org/reference/subject/economics/keynes/general-theory/ch12.htm) · 原文 | [Chapter 12. The State of Long-Term Expectation](https://www.marxists.org/reference/subject/economics/keynes/general-theory/ch12.htm) · 原文 |
| 7 | 人会完全靠精确计算来决定要不要创业吗？ | 无匹配词 | 命中 | [Chapter 12. The State of Long-Term Expectation](https://www.marxists.org/reference/subject/economics/keynes/general-theory/ch12.htm) · 原文 | [Chapter 12. The State of Long-Term Expectation](https://www.marxists.org/reference/subject/economics/keynes/general-theory/ch12.htm) · 原文 |
| 8 | 机器替大家干活以后，我们每周还要上几天班？ | 未召回 | 命中 | [Economic Possibilities for our Grandchildren](https://www.economicsnetwork.ac.uk/archive/keynes_persuasion/Economic_Possibilities_for_our_Grandchildren.htm) · 原文 | [Saving and Spending](https://www.economicsnetwork.ac.uk/archive/keynes_persuasion/Saving_and_Spending.htm) · 原文 |
| 9 | 通货膨胀对拿固定收入的人和欠债的人分别有什么影响？ | 无匹配词 | 命中 | [CHAPTER I THE CONSEQUENCES TO SOCIETY OF CHANGES IN THE VALUE OF MONEY](https://www.gutenberg.org/files/65278/65278-h/65278-h.htm) · 原文 | [CHAPTER I THE CONSEQUENCES TO SOCIETY OF CHANGES IN THE VALUE OF MONEY](https://www.gutenberg.org/files/65278/65278-h/65278-h.htm) · 原文 |
| 10 | 为什么利率降得很低，企业还是不肯投资？ | 无匹配词 | 命中 | [Chapter 22. Notes on the Trade Cycle](https://www.marxists.org/reference/subject/economics/keynes/general-theory/ch22.htm) · 原文 | [Chapter 22. Notes on the Trade Cycle](https://www.marxists.org/reference/subject/economics/keynes/general-theory/ch22.htm) · 原文 |
| 11 | 经济衰退时，降低所有人的工资就能消除失业吗？ | 无匹配词 | 命中 | [Chapter 18. The General Theory of Employment Re-Stated](https://www.marxists.org/reference/subject/economics/keynes/general-theory/ch18.htm) · 原文 | [Chapter 19. Changes in Money-Wages](https://www.marxists.org/reference/subject/economics/keynes/general-theory/ch19.htm) · 原文 |
| 12 | 如果你给罗斯福写信，会劝他先推改革还是先救经济？ | 无匹配词 | 命中 | [An Open Letter to President Roosevelt (PDF 2)](https://tsd.naomiklein.org/files/resources/pdfs/keynes-roosevelt-1933.pdf#page=2) · 原文 | [An Open Letter to President Roosevelt (PDF 5)](https://tsd.naomiklein.org/files/resources/pdfs/keynes-roosevelt-1933.pdf#page=5) · 原文 |

### 冯·诺依曼

|题号|中文问题|扩充前|扩充后|首段|第二段|
|---|---|---|---|---|---|
| 13 | 计算机为什么能把程序和数据放在同一个存储器里？ | 命中 | 命中 | [Preliminary Discussion of the Logical Design of an Electronic Computing Instrument](https://people.csail.mit.edu/ledlie/resources/papers/1963/neuman63.html) · 原文 | [Turing Machines](https://plato.stanford.edu/entries/turing-machine/) · 参考 |
| 14 | 计算机的运算器、控制器和存储器各有什么用？ | 无匹配词 | 命中 | [Preliminary Discussion of the Logical Design of an Electronic Computing Instrument](https://people.csail.mit.edu/ledlie/resources/papers/1963/neuman63.html) · 原文 | [First Draft of a Report on the EDVAC (PDF 8)](https://ics.uci.edu/~jajones/INF102-S18/readings/01_vonneumann.pdf#page=8) · 原文 |
| 15 | 为什么电子计算机可以用二进制而不用十进制？ | 无匹配词 | 命中 | [First Draft of a Report on the EDVAC (PDF 12)](https://ics.uci.edu/~jajones/INF102-S18/readings/01_vonneumann.pdf#page=12) · 原文 | [The General and Logical Theory of Automata (PDF 5)](https://www.dna.caltech.edu/courses/cs191/paperscs191/vonneumann1951.pdf#page=5) · 原文 |
| 16 | 机器的存储器和人的记忆有什么不同？ | 命中 | 命中 | [Probabilistic Logics and the Synthesis of Reliable Organisms from Unreliable Components (PDF 56)](https://www.mit.edu/~6.454/papers/pierce_1952.pdf#page=56) · 原文 | [The General and Logical Theory of Automata (PDF 8)](https://www.dna.caltech.edu/courses/cs191/paperscs191/vonneumann1951.pdf#page=8) · 原文 |
| 17 | 零和博弈里该怎么把最坏的损失降到最低？ | 命中 | 命中 | [Game Theory](https://plato.stanford.edu/entries/game-theory/) · 参考 | [Game Theory](https://plato.stanford.edu/entries/game-theory/) · 参考 |
| 18 | 对手能猜到我的下一步，随机出招为什么有用？ | 命中 | 命中 | [Game Theory](https://plato.stanford.edu/entries/game-theory/) · 参考 | [On the Theory of Games of Strategy (PDF 4)](https://cs.uwaterloo.ca/~y328yu/classics/vonNeumann.pdf#page=4) · 原文 |
| 19 | 一堆经常出错的元件怎么能组成可靠的机器？ | 无匹配词 | 命中 | [The General and Logical Theory of Automata (PDF 10)](https://www.dna.caltech.edu/courses/cs191/paperscs191/vonneumann1951.pdf#page=10) · 原文 | [The General and Logical Theory of Automata (PDF 5)](https://www.dna.caltech.edu/courses/cs191/paperscs191/vonneumann1951.pdf#page=5) · 原文 |
| 20 | 一个自动机能不能制造出另一个跟自己一样的自动机？ | 无匹配词 | 命中 | [The General and Logical Theory of Automata (PDF 16)](https://www.dna.caltech.edu/courses/cs191/paperscs191/vonneumann1951.pdf#page=16) · 原文 | [The General and Logical Theory of Automata (PDF 16)](https://www.dna.caltech.edu/courses/cs191/paperscs191/vonneumann1951.pdf#page=16) · 原文 |
| 21 | 数学和经验世界到底有什么关系？ | 命中 | 命中 | [The Mathematician (PDF 1)](https://hsnamkoong.github.io/assets/pdf/TheMathematician.pdf#page=1) · 原文 | [The Mathematician (PDF 7)](https://hsnamkoong.github.io/assets/pdf/TheMathematician.pdf#page=7) · 原文 |
| 22 | 计算机按固定算法生成的数字，真的算随机吗？ | 无匹配词 | 命中 | [Various Techniques Used in Connection With Random Digits (PDF 1)](https://mcnp.lanl.gov/pdf_files/InBook_Computing_1961_Neumann_JohnVonNeumannCollectedWorks_VariousTechniquesUsedinConnectionwithRandomDigits.pdf#page=1) · 参考 | [Various Techniques Used in Connection With Random Digits (PDF 1)](https://mcnp.lanl.gov/pdf_files/InBook_Computing_1961_Neumann_JohnVonNeumannCollectedWorks_VariousTechniquesUsedinConnectionwithRandomDigits.pdf#page=1) · 参考 |
| 23 | 经济均衡增长时，生产扩张率和利率有什么关系？ | 无匹配词 | 命中 | [A Model of General Economic Equilibrium (PDF 9)](https://competitionandappropriation.econ.ucla.edu/wp-content/uploads/sites/95/2017/08/VonNeumannGrowthFixedPoint.pdf#page=9) · 原文 | [A Model of General Economic Equilibrium (PDF 3)](https://competitionandappropriation.econ.ucla.edu/wp-content/uploads/sites/95/2017/08/VonNeumannGrowthFixedPoint.pdf#page=3) · 原文 |
| 24 | 技术带来的危险，能靠禁止技术进步来消除吗？ | 未召回 | 命中 | [Can We Survive Technology? (PDF 13)](https://sseh.uchicago.edu/doc/von_Neumann_1955.pdf#page=13) · 原文 | [Can We Survive Technology? (PDF 15)](https://sseh.uchicago.edu/doc/von_Neumann_1955.pdf#page=15) · 原文 |

### 新增口语题

|题号|中文问题|扩充前|扩充后|首段|第二段|
|---|---|---|---|---|---|
| 25 | 我把工资全存了，街坊也这样做，店里的生意会怎么样？ | 未测 | 命中 | [Wait, Is Saving Good or Bad? The Paradox of Thrift](https://www.stlouisfed.org/publications/page-one-economics/2012/05/01/wait-is-saving-good-or-bad-the-paradox-of-thrift) · 参考 | [Chapter 10. The Marginal Propensity to Consume and the Multiplier](https://www.marxists.org/reference/subject/economics/keynes/general-theory/ch10.htm) · 原文 |
| 26 | 要是每年东西越来越贵，靠固定年金过日子的人怎么办？ | 未测 | 无匹配词 | [The Economic Consequences of Mr. Churchill](https://www.economicsnetwork.ac.uk/archive/keynes_persuasion/The_Economic_Consequences_of_Mr._Churchill.htm) · 原文 | [The Economic Consequences of Mr. Churchill](https://www.economicsnetwork.ac.uk/archive/keynes_persuasion/The_Economic_Consequences_of_Mr._Churchill.htm) · 原文 |
| 27 | 技术越进步，为什么反而有人会暂时没工作？ | 未测 | 命中 | [Economic Possibilities for our Grandchildren](https://www.economicsnetwork.ac.uk/archive/keynes_persuasion/Economic_Possibilities_for_our_Grandchildren.htm) · 原文 | [The Great Slump of 1930](https://www.economicsnetwork.ac.uk/archive/keynes_persuasion/The_Great_Slump_of_1930.htm) · 原文 |
| 28 | 经济不景气的时候，政府借钱盖房子会挤掉私人的生意吗？ | 未测 | 命中 | [A Programme of Expansion](https://www.economicsnetwork.ac.uk/archive/keynes_persuasion/A_Programme_of_Expansion.htm) · 原文 | [Chapter 8. The Propensity to Consume: I. The Objective Factors](https://www.marxists.org/reference/subject/economics/keynes/general-theory/ch08.htm) · 原文 |
| 29 | 一部机器能把自己的说明书交给它造出来的下一部机器吗？ | 未测 | 命中 | [The General and Logical Theory of Automata (PDF 16)](https://www.dna.caltech.edu/courses/cs191/paperscs191/vonneumann1951.pdf#page=16) · 原文 | [The General and Logical Theory of Automata (PDF 16)](https://www.dna.caltech.edu/courses/cs191/paperscs191/vonneumann1951.pdf#page=16) · 原文 |
| 30 | 每个零件都有可能坏掉，为什么多装几组会有用？ | 未测 | 命中 | [First Draft of a Report on the EDVAC (PDF 13)](https://ics.uci.edu/~jajones/INF102-S18/readings/01_vonneumann.pdf#page=13) · 原文 | [Probabilistic Logics and the Synthesis of Reliable Organisms from Unreliable Components (PDF 56)](https://www.mit.edu/~6.454/papers/pierce_1952.pdf#page=56) · 原文 |
| 31 | 机器里只用两种状态也能做算术吗？ | 未测 | 命中 | [The General and Logical Theory of Automata (PDF 5)](https://www.dna.caltech.edu/courses/cs191/paperscs191/vonneumann1951.pdf#page=5) · 原文 | [Probabilistic Logics and the Synthesis of Reliable Organisms from Unreliable Components (PDF 60)](https://www.mit.edu/~6.454/papers/pierce_1952.pdf#page=60) · 原文 |
| 32 | 数学一旦脱离现实，长久下去会出什么问题？ | 未测 | 命中 | [The Mathematician (PDF 10)](https://hsnamkoong.github.io/assets/pdf/TheMathematician.pdf#page=10) · 原文 | [The Mathematician (PDF 7)](https://hsnamkoong.github.io/assets/pdf/TheMathematician.pdf#page=7) · 原文 |
