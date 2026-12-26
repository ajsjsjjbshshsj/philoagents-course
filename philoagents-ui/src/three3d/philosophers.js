// West and east window bays leave a clear aisle and a route to the south door.
export const PHILOSOPHERS = [
  ['socrates', '苏格拉底', 'ΣΩΚΡΑΤΗΣ', -.65, 16],
  ['plato', '柏拉图', 'Plato', -4.64, 17],
  ['aristotle', '亚里士多德', 'Aristotle', 4.64, 17],
  ['confucius', '孔子', 'Confucius', -4.64, 21],
  ['newton', '牛顿', 'Isaac Newton', 4.64, 21],
  ['hegel', '黑格尔', 'G. W. F. Hegel', -4.64, 13],
  ['marx', '马克思', 'Karl Marx', 4.64, 13],
  ['nietzsche', '尼采', 'Friedrich Nietzsche', .85, 9.65],
  ['turing', '图灵', 'Alan Turing', -4.64, 25],
  ['von-neumann', '冯·诺依曼', 'John von Neumann', 4.64, 25],
  ['kant', '康德', 'Immanuel Kant', -4.64, 9],
  ['keynes', '凯恩斯', 'J. M. Keynes', 4.64, 9],
].map(([id, zh, name, x, z]) => ({ id, zh, name, displayName: zh, portrait: true, pos: [x, z] }));

export const portraitById = new Map(PHILOSOPHERS.map(person => [person.id, person]));
