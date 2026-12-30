export const pairings = [
  ['劳动与自由', ['marx','keynes','nietzsche'], '机器把产量翻倍了，应该涨工资还是把周五还给员工？'],
  ['机器与理解', ['turing','newton','von-neumann'], '隔着屏幕聊了半年都没识破对方是机器，这足以证明它懂我吗？'],
  ['人情与原则', ['confucius','kant','socrates'], '好友求我替他隐瞒一次考试作弊，我该答应吗？'],
  ['艺术与承认', ['plato','aristotle','hegel'], '如果一幅画无人欣赏，画家还算成功吗？'],
];

export function positions(room) {
  return room.guests.map(id => room.lines.findLast(t => t.speaker === id)).filter(Boolean);
}

// Only the public fields needed to render the image leave the discussion UI.
export function comparison(room, pick) {
  const seats = positions(room).map(({speaker,emotion,point}) => ({speaker,emotion,point}));
  if (seats.length < 2) return null;
  const {speaker, line} = room.lines[pick] || room.lines.findLast(t => t.challenge) || room.lines.at(-1);
  return {seats, speaker, line, topic:room.topic};
}
