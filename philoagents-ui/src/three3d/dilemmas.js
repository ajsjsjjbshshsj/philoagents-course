// Editorial prompts, not attributed quotations. A day is a Beijing calendar day.
const topics = [
  {
    title: '谁的作品',
    scene: '你花了半年构思一幅画，AI 用十秒把它画了出来。比赛允许用 AI，奖状上却只能写一个名字。',
    question: '你会署自己的名吗？',
    choices: ['我会署名，构思才是这幅画的灵魂。', '我不署名，我画不出这幅画。', '我会署名，但要把过程写清楚。'],
    guests: [['turing', '机器也能创作吗'], ['aristotle', '构思和手艺'], ['marx', '谁的劳动被看见']],
  },
  {
    title: '善意的谎言',
    scene: '朋友明天就要上台，今晚却唱砸了最后一次彩排。散场时，他拉住你问自己唱得好不好。',
    question: '你会说实话吗？',
    choices: ['我会直说，他信得过我才开口问。', '我会夸他，今晚他最需要信心。', '我只提一处他现在能改的地方。'],
    guests: [['kant', '诚实的边界'], ['confucius', '朋友之间怎么劝'], ['socrates', '什么才是对他好']],
  },
  {
    title: '被买走的夏天',
    scene: '小时候最好的朋友约你重走一次回家的路。偏偏那天有场面试，错过就得再等一年，朋友下周又要远走。',
    question: '这一天，你留给谁？',
    choices: ['我去见朋友，有些夏天回不来。', '我去面试，往后我可以去看他。', '我想先问朋友，这次见面对他有多重要。'],
    guests: [['confucius', '旧交与承诺'], ['keynes', '不确定的明天'], ['aristotle', '友谊在生活中的位置']],
  },
  {
    title: '无人知道的善举',
    scene: '一笔捐款足够修好村里的桥。捐款人只有一个要求，把桥改成他的名字。那座桥原来以一位老船夫命名。',
    question: '你会同意改名吗？',
    choices: ['我同意，先让大家过得了河。', '我拒绝，村子的记忆不能卖。', '我想请每天过桥的人来决定。'],
    guests: [['hegel', '名字背后的承认'], ['kant', '善意和动机'], ['confucius', '如何记得前人']],
  },
  {
    title: '按下预知键',
    scene: '一部机器能准确说出你十年后的职业。如果你听完预言，无论接下来做什么，它都会成真。',
    question: '你要听吗？',
    choices: ['我要听，知道终点反而安心。', '我不听，我怕从此只照着答案活。', '我想知道，不听就能改变结果吗？'],
    guests: [['newton', '可预测的世界'], ['turing', '预测自己的机器'], ['nietzsche', '能否爱上命运']],
  },
  {
    title: '最后一个名额',
    scene: '你带队参加比赛，只剩一个上场名额。一名队员苦练了一年，另一名刚来三天，成绩却更好。',
    question: '你让谁上场？',
    choices: ['我选练了一年的人，坚持值得回报。', '我选成绩好的人，我得对全队负责。', '我想公开比一次，让两人自己争取。'],
    guests: [['aristotle', '如何分配才公平'], ['von-neumann', '规则如何改变选择'], ['plato', '合适的人与岗位']],
  },
  {
    title: '复制的故人',
    scene: '一个程序读完了你和故友所有的短信。今天，它用那个人的口吻发来一句只有你们俩才懂的玩笑。',
    question: '你会回消息吗？',
    choices: ['我会回，我想再笑一次。', '我不会回，我想保留最后一次告别。', '我想回一句，但不想让它再接话。'],
    guests: [['turing', '像一个人意味着什么'], ['plato', '原物与影子'], ['confucius', '如何怀念故人']],
  },
  {
    title: '一张匿名选票',
    scene: '公司决定把今年的奖金平分，前提是所有人都同意。只要有人匿名反对，就按业绩分。你今年业绩第一。',
    question: '你会投反对票吗？',
    choices: ['我反对，多干的活应该算数。', '我同意平分，业绩也靠同事托举。', '我想先弄明白，业绩是谁定的。'],
    guests: [['marx', '合作中的劳动'], ['von-neumann', '匿名投票的策略'], ['keynes', '收入和激励']],
  },
  {
    title: '消失的掌声',
    scene: '明天起，你依然能发表作品，别人也依然能看见。只是你再也看不到点赞、评论，也不知道有多少读者。',
    question: '你还会继续写吗？',
    choices: ['我照写，写清楚一件事就很痛快。', '我会停笔，我写作就是想有人回应。', '我会写给一个具体的人。'],
    guests: [['nietzsche', '谁在替我估价'], ['hegel', '他人的承认'], ['socrates', '写作究竟为了谁']],
  },
  {
    title: '第二次人生',
    scene: '你可以回到十年前，纠正最后悔的一次选择。代价是从那天起结识的人，你们未必还能相遇。',
    question: '你愿意重来吗？',
    choices: ['我愿意，我还想试一次。', '我不愿意，我舍不得现在的人。', '我想先分清，我后悔的是选择还是结果。'],
    guests: [['nietzsche', '能否肯定这一生'], ['hegel', '走过的路与今天的我'], ['socrates', '后悔究竟指向什么']],
  },
  {
    title: '看见真相',
    scene: '你发现一张令全城人团结起来的英雄照片其实是摆拍。照片里的救援发生过，只是当天没人拍下来。',
    question: '你会揭穿它吗？',
    choices: ['我会公开，真实的事也不该靠假照片证明。', '我不说，我怕大家连救援也不信了。', '我会先请当事人讲出那天的经过。'],
    guests: [['plato', '影像和真实'], ['newton', '证据能证明什么'], ['kant', '诚实的代价']],
  },
  {
    title: '最慢的一天',
    scene: '一种新工具让你半天就能完成一天的工作。工资不变，也没人要求你多做。你第一次有了整段空闲。',
    question: '下午，你打算做什么？',
    choices: ['我去散步，我一直想有个自己的下午。', '我再接一份活，趁现在多挣一点。', '我想把方法教给同事，让大家一起早点走。'],
    guests: [['keynes', '闲暇与富足'], ['marx', '省下的时间归谁'], ['aristotle', '如何度过自由时间']],
  },
  {
    title: '三倍薪水',
    scene: '有份工作，薪水是现在的三倍。代价是每天都得做一件自己瞧不起的事。',
    question: '这份工作，你接吗？',
    choices: ['我接，先攒够能离开的钱。', '我不接，我得跟自己过一辈子。', '我拿不准，得看那件事会伤害谁。'],
    guests: [['socrates', '钱究竟能换来什么'], ['marx', '卖掉时间的代价'], ['nietzsche', '谁在定义我的价值']],
  },
  {
    title: '那一步棋',
    scene: '你正在下一盘决定冠军归属的棋。对手离席时，你发现他刚才不小心把棋子碰错了一格。裁判没看见。',
    question: '你会提醒他吗？',
    choices: ['我会提醒，我想赢的是棋。', '我不提醒，看好棋盘也是比赛的一部分。', '我交给裁判决定。'],
    guests: [['von-neumann', '规则与取胜'], ['kant', '如果人人都这样做'], ['newton', '如何还原那一步']],
  },
];

export function dailyDilemma(now = Date.now()) {
  const local = new Date(now + 8 * 3600000);
  const day = Math.floor(local.getTime() / 86400000);
  return {
    ...topics[((day % topics.length) + topics.length) % topics.length],
    day,
    date: `${local.getUTCMonth() + 1} 月 ${local.getUTCDate()} 日`,
  };
}

// The first three lenses are written for the day's topic. The other nine
// are invitations to explore a question, never quotations or attributed positions.
const lenses = {
  socrates: '这个理由经得起反例吗', plato: '表象与真实', aristotle: '怎样才算恰到好处',
  confucius: '换位与承诺', newton: '什么证据会改变判断', hegel: '冲突的两面',
  marx: '谁劳动，谁受益', nietzsche: '谁在替我决定价值', turing: '怎样检验这个判断',
  'von-neumann': '换条规则会怎样', kant: '人人都能这样做吗', keynes: '眼前与长远的代价',
};

export function dailyGuests(topic) {
  const featured = new Set(topic.guests.map(([id]) => id));
  return [...topic.guests, ...Object.entries(lenses).filter(([id]) => !featured.has(id))];
}

export function openingDraft(topic, index, speaker = topic.guests[0][0]) {
  if (!topic.choices[index]) throw new RangeError('Choose a position first');
  const guest = dailyGuests(topic).find(([id]) => id === speaker);
  if (!guest) throw new RangeError('Unknown speaker');
  return `今日一问「${topic.title}」${topic.scene} 我的选择：${topic.choices[index]} 想听你谈谈「${guest[1]}」。`;
}
