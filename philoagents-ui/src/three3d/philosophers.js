// Only Socrates is connected to a conversation. These other IDs are visual placeholders.
export const PHILOSOPHERS = [
  ['socrates', '苏格拉底', 'Socrates', -0.65, 16],
  ['plato', '柏拉图', 'Plato', -6, -15],
  ['aristotle', '亚里士多德', 'Aristotle', 4, -15],
  ['confucius', '孔子', 'Confucius', 13, -9],
  ['newton', '牛顿', 'Newton', 17, 1],
  ['hegel', '黑格尔', 'Hegel', 12, 10],
  ['marx', '马克思', 'Marx', 9, 19],
  ['nietzsche', '尼采', 'Nietzsche', -10, 17],
  ['turing', '图灵', 'Turing', -14, 8],
  ['von-neumann', '冯·诺依曼', 'Von Neumann', -17, -1],
  ['kant', '康德', 'Kant', -13, -9],
  ['keynes', '凯恩斯', 'Keynes', 16, -16],
].map(([id, zh, name, x, z], i) => ({
  id, zh, name, pos: [x, z],
  color: [0xded6c2, 0x536679, 0x956047, 0x687360][i % 4],
  accent: 0xc9a261, hair: i % 2 ? 0x584434 : 0xafa899,
  beard: ['plato', 'aristotle', 'confucius', 'marx', 'nietzsche'].includes(id),
}));
