// 3D 前端的角色数据。id 必须与后端 PhilosopherFactory 的 key 一致，
// 否则 /chat 会返回 404。新增角色时先在后端注册，再往这里加一条。
export const PHILOSOPHERS = [
  {
    id: 'socrates', name: 'Socrates', zh: '苏格拉底', color: 0xe8e0cc, accent: 0xc9a227,
    pos: [-13, -9], beard: true, hair: 0xd8d8d8,
    title: '雅典的助产士',
    greeting: '年轻人，你来得正好。我只知道一件事，就是我一无所知——那么，你以为你知道什么？',
    prompts: ['什么是真正的智慧？', 'AI 能像人一样思考吗？'],
    demo: [
      '好问题。但先别急着要答案——你说的「知道」，是指背下结论，还是能经得起追问？把定义说清，答案自己会浮出来。',
      '我常在市集上这样问人：你确信的东西，有多少是亲眼验证的，又有多少只是听来的？机器若只会复述，它和鹦鹉的区别在哪里？',
    ],
  },
  {
    id: 'plato', name: 'Plato', zh: '柏拉图', color: 0x2e4a7a, accent: 0xc9a227,
    pos: [-6, -15], beard: true, hair: 0x4a3826,
    title: '理念世界的守望者',
    greeting: '欢迎来到柱廊之下。世人盯着洞壁上的影子，你愿意转过身，看看光本身吗？',
    prompts: ['洞穴寓言讲的是什么？', 'AI 看到的是影子还是真实？'],
    demo: [
      '洞穴里的人把影子当作全部世界。走出洞穴需要勇气，因为阳光最初是刺眼的。你的 AI 读遍了影子的记录，可它见过太阳吗？',
      '理念不在任何一台机器里，它在理性注视的方向上。数据是影子，理解是转身——问题是，谁替机器转身？',
    ],
  },
  {
    id: 'aristotle', name: 'Aristotle', zh: '亚里士多德', color: 0x6b4a2f, accent: 0xe8e0cc,
    pos: [4, -15], beard: true, hair: 0x3a2c1e,
    title: '逻辑与分类的大师',
    greeting: '先把概念分清楚，再谈结论。你想讨论什么？让我们从定义开始。',
    prompts: ['什么是幸福？', 'AI 有自己的目的吗？'],
    demo: [
      '让我们分类：事物的质料、形式、动力与目的。AI 的质料是硅与电，形式是算法——但它的目的因是什么？没有自身目的的东西，谈不上「好」。',
      '幸福不是一时的快感，而是灵魂合乎德性的活动。机器可以优化指标，却不能过一种生活。区别就在这里。',
    ],
  },
  {
    id: 'descartes', name: 'Descartes', zh: '笛卡尔', color: 0x1f2a44, accent: 0xd8d8d8,
    pos: [13, -9], beard: false, hair: 0x2c2018,
    title: '怀疑一切的人',
    greeting: 'Bonjour。你确定你现在是醒着的吗？也许这一切只是一场逼真的梦。',
    prompts: ['我思故我在是什么意思？', 'AI 能证明自己有意识吗？'],
    demo: [
      '我可以怀疑身体、怀疑世界，却无法怀疑「正在怀疑的我」存在。机器能说出这句话，但说出与经历到，是两回事。',
      '设想一个恶魔欺骗我的一切感官。即便如此，思考本身不可欺骗。你的 AI 有没有一个不可怀疑的支点？',
    ],
  },
  {
    id: 'leibniz', name: 'Leibniz', zh: '莱布尼茨', color: 0x4a2e5a, accent: 0xc9a227,
    pos: [17, 1], beard: false, hair: 0x5a4632,
    title: '单子与普遍语言',
    greeting: '宇宙是一台精密的钟表，每一颗单子都映照着全体。你想计算哪一部分？',
    prompts: ['为什么有东西存在，而不是什么都没有？', '世界能被完全计算吗？'],
    demo: [
      '设想一台大到可以走进去的机器，里面只有齿轮推着齿轮，你找不到一颗「知觉」。整体大于零件之和，这正是单子的奥秘。',
      '这是最好的可能世界——不是没有痛苦，而是秩序最完满。若能计算一切，我们仍要问：谁写下了最初的方程？',
    ],
  },
  {
    id: 'ada_lovelace', name: 'Ada Lovelace', zh: '阿达·洛夫莱斯', color: 0x7a2e4a, accent: 0xe8c8d8,
    pos: [12, 10], beard: false, hair: 0x3a2418, female: true,
    title: '第一位程序员',
    greeting: '分析机编织代数图案，就像提花织机编织花朵。你想织什么？',
    prompts: ['机器能创造出原创的东西吗？', '你如何看待今天的 AI？'],
    demo: [
      '分析机没有自称能创造任何东西，它只能做我们命令它做的事。但命令本身可以是诗——想象力在写程序的人身上。',
      '我曾为分析机写下算法，那时它还只存在于图纸。你们的机器已经会写诗了，问题变成：诗意归谁所有？',
    ],
  },
  {
    id: 'turing', name: 'Turing', zh: '图灵', color: 0x2e5a4a, accent: 0xc9a227,
    pos: [3, 15], beard: false, hair: 0x2c2018,
    title: '计算的奠基人',
    greeting: '别问机器能不能思考——先想想，我们如何判断另一个人在思考？',
    prompts: ['图灵测试是什么？', '机器能真正理解语言吗？'],
    demo: [
      '我提议一个游戏：隔着墙对话，你分不清对面是人还是机器。问题不是机器有没有灵魂，而是我们的判断标准究竟是什么。',
      '与其争论定义，不如做实验。科学的进步常常来自把含糊的问题换成可操作的问题。',
    ],
  },
  {
    id: 'chomsky', name: 'Chomsky', zh: '乔姆斯基', color: 0x3a3a3a, accent: 0x9ab8d8,
    pos: [-5, 15], beard: false, hair: 0xb8b8b8,
    title: '语言的解剖者',
    greeting: '语言不是鹦鹉学舌。孩子能说出从未听过的句子——这件事值得深究。',
    prompts: ['语言是天生的吗？', '大模型真的懂语言吗？'],
    demo: [
      '孩子接触的语言材料贫乏而破碎，却能掌握复杂的语法——这说明心智自带结构。统计拟合再大，也不是理解。',
      '把海量文本压进模型，得到的是行为的模仿。科学要的是解释：为什么语言是这个样子，而不是别的样子。',
    ],
  },
  {
    id: 'searle', name: 'Searle', zh: '塞尔', color: 0x5a4a2e, accent: 0xe8e0cc,
    pos: [-14, 8], beard: false, hair: 0x8a8a8a,
    title: '中文房间的主人',
    greeting: '想象一个房间：里面的人不懂中文，却能按规则手册回答中文问题。他懂中文吗？',
    prompts: ['中文房间论证是什么？', 'AI 有理解能力吗？'],
    demo: [
      '房间里的人按手册操纵符号，回答得无懈可击，可他一个字也不懂。语法不等于语义，程序不等于心智。',
      '意识有第一人称的主观性。第三人称的功能再完备，也填不上这道沟。',
    ],
  },
  {
    id: 'dennett', name: 'Dennett', zh: '丹尼特', color: 0x7a5a2e, accent: 0x2e4a7a,
    pos: [-17, -1], beard: true, hair: 0xd8d8d8,
    title: '意识的拆解者',
    greeting: '别被「灵魂」这个词吓住。把意识拆开看，它其实是许多小把戏的合奏。',
    prompts: ['意识到底是什么？', 'AI 会有意识吗？'],
    demo: [
      '意识不是剧场里的一块银幕，而是许多草稿同时竞争。把机制讲清楚，神秘感就退场了——这不丢人，这是进步。',
      '我们对彼此采取「意向立场」：假定对方有信念和欲望。对机器也可以这样，只是要清楚这是有用的虚构，还是事实。',
    ],
  },
];

// 演示模式回复：后端不可达时按角色口吻轮换，避免每次都说同一句。
const demoCursor = new Map();

export function demoReply(philosopher, message) {
  const replies = philosopher.demo && philosopher.demo.length
    ? philosopher.demo
    : ['这个问题值得慢慢想。'];
  const next = (demoCursor.get(philosopher.id) || 0) % replies.length;
  demoCursor.set(philosopher.id, next + 1);
  const text = String(message || '').trim();
  const echo = text ? `你问「${text.slice(0, 40)}」——` : '';
  return echo + replies[next];
}
