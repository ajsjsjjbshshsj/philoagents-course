import { getPlayerId } from '../playerId.js';
import { readPlay, writePlay } from '../services/playProgress.js';
import { offerInscription } from './InscriptionCard.js';

const stages = [
  ['立论', '用一句话说出你的主张'],
  ['举例', '举个例子，让他看见你的理由'],
  ['反驳', '接住他的反例，指出差别或修正观点'],
  ['收束', '什么条件下，你会改变看法？'],
];
const rubric = [
  ['reason', '给出理由', '用一个具体例子支持立场。'],
  ['counter', '回应反例', '解释反例为什么成立，或在哪一步不成立。'],
  ['scope', '划出边界', '说明你的结论在什么情况下需要改变。'],
];
const verdicts = {
  persuaded: '本场胜出', draw: '本场平局', challenge: '本场未胜', unrated: '本场未评议',
};

export function debateLabel(info) {
  if (!info) return '';
  return verdicts[info.verdict] || stages[info.round - 1]?.[0] || '';
}

// Only a confirmed server receipt moves the cursor. Closing the portrait
// pauses the exchange in this tab. A new speaker has a different cursor.
export class Debate {
  constructor(portrait, input, hideHistory) {
    this.portrait = portrait;
    this.input = input;
    this.placeholder = input.placeholder;
    this.games = new Map();
    this.toggle = document.createElement('button');
    this.toggle.className = 'history-toggle debate-toggle';
    this.toggle.type = 'button';
    portrait.inscribeBtn.before(this.toggle);
    this.strip = document.createElement('div');
    this.strip.className = 'debate-strip';
    this.strip.hidden = true;
    this.strip.setAttribute('role', 'status');
    portrait.entry.before(this.strip);
    this.lead = document.createElement('div');
    this.lead.className = 'debate-lead';
    this.lead.hidden = true;
    portrait.sage.parentElement.before(this.lead);
    input.addEventListener('input', () => this.preview());
    const panel = this.panel = document.createElement('dialog');
    panel.className = 'debate-panel';
    panel.setAttribute('aria-labelledby', 'debate-heading');
    panel.innerHTML = `
      <button class="debate-close" type="button" aria-label="合上辩论">×</button>
      <div class="debate-eyebrow">柱廊交锋　·　四轮</div>
      <h3 id="debate-heading"></h3>
      <p></p>
      <ol></ol>
      <small></small>
      <section class="debate-replay" hidden>
        <div aria-label="回看交锋"></div>
        <p class="debate-claim"></p>
        <p class="debate-answer"></p>
        <button class="debate-share" type="button">刻下这轮交锋</button>
      </section>
      <footer><button type="button" class="debate-back">返回</button>
        <button type="button" class="debate-action"></button></footer>`;
    portrait.root.append(panel);
    this.find = selector => panel.querySelector(selector);
    this.find('.debate-close').onclick = this.find('.debate-back').onclick = () => panel.close();
    panel.onkeydown = e => e.stopPropagation();
    this.toggle.onclick = () => {
      hideHistory();
      this.show();
    };
  }

  open(person) {
    this.failed = false;
    this.person = person;
    this.owner = getPlayerId();
    this.key = this.owner + '/' + person.id;
    this.game = this.lookup(person.id);
    this.toggle.disabled = true;
    this.render();
  }

  close() {
    this.panel.close();
    this.input.placeholder = this.placeholder;
  }

  get active() { return this.game && !this.game.verdict; }

  lookup(id) {
    const key = getPlayerId() + '/' + id;
    if (!this.games.has(key)) {
      const game = readPlay('debate/' + id);
      if (game && Number.isInteger(game.round) && game.round >= 0 && game.round <= 4 &&
          (game.round === 4 ? Object.hasOwn(verdicts, game.verdict) : !game.verdict) &&
          (!game.round || (typeof game.previous === 'string' && Array.isArray(game.exchanges) &&
            game.exchanges.length === game.round && game.exchanges.every(t => t?.philosopher_id === id)))) {
        this.games.set(key, game);
      }
    }
    return this.games.get(key);
  }

  ongoing(id) {
    const game = this.lookup(id);
    return game && !game.verdict;
  }

  request() {
    if (this.active) return { previous: this.game.previous };
  }

  record(turn, result) {
    if (turn.player !== getPlayerId() || turn.player !== this.owner) return;
    if (!turn.debate) {
      this.setGame(null);
    } else if (result.debate) {
      const exchanges = result.debate.round === 1 ? [] : [...(this.game?.exchanges || [])];
      exchanges[result.debate.round - 1] = {
        philosopher_id: this.person.id, user_message: turn.message,
        assistant_message: result.response, emotion: result.emotion,
      };
      this.setGame({ ...result.debate, previous: turn.request, exchanges });
    }
  }

  preview() {
    if (this.lead.hidden) return;
    this.lead.textContent = this.input.value || '人有权选择躺平吗？从这句开始，或写下你更想辩的观点。';
  }

  sending() {
    this.toggle.disabled = true;
    this.lead.hidden = true;
  }

  render() {
    const finished = !!this.game?.verdict;
    const disputed = /我反对|不同意|我不认同|凭什么|我认为|我主张/.test(this.portrait.turn?.user_message || '');
    this.toggle.textContent = this.active ? '休战' : finished ? '看评议' : disputed ? '接招' : '辩一场';
    this.strip.hidden = !this.game;
    this.portrait.root.classList.toggle('debating', !!this.active);
    this.lead.hidden = this.game?.round !== 0 || this.toggle.disabled || this.failed;
    this.preview();
    this.input.placeholder = this.placeholder;
    if (!this.game) return;
    if (finished) {
      this.strip.textContent = '四轮已毕　·　' + debateLabel(this.game);
      return;
    }
    const next = this.game.round;
    this.input.placeholder = next === 0 ? '写下你的立场' : '说说你的看法';
    const steps = document.createElement('span');
    steps.setAttribute('aria-hidden', 'true');
    for (let i = 0; i < stages.length; i++) {
      const mark = document.createElement('i');
      if (i <= next) mark.className = i < next ? 'done' : 'current';
      steps.append(mark);
    }
    const hint = document.createElement('small');
    hint.textContent = stages[next][1];
    this.strip.replaceChildren(steps, `${next + 1} / 4　${stages[next][0]}`, hint);
  }

  replay() {
    const section = this.find('.debate-replay');
    const turns = this.game?.exchanges;
    section.hidden = !this.game?.verdict || !turns?.length;
    if (section.hidden) return;
    const row = section.querySelector('div');
    row.replaceChildren();
    const select = (turn, i) => {
      for (const b of row.children) b.setAttribute('aria-pressed', String(b.dataset.round === String(i)));
      this.find('.debate-claim').textContent = '我　' + turn.user_message;
      this.find('.debate-answer').textContent = this.person.zh + '　' + turn.assistant_message;
      this.find('.debate-share').onclick = () => offerInscription({
        ...turn, cardHeading: '柱廊交锋　·　' + stages[i][0],
        cardFooter: debateLabel(this.game) + '  /  第 ' + (i + 1) + ' 轮',
      });
    };
    turns.forEach((turn, i) => {
      const button = document.createElement('button');
      button.type = 'button';
      button.dataset.round = i;
      button.textContent = stages[i][0];
      button.onclick = () => select(turn, i);
      row.append(button);
    });
    // Prefer the exchange that answered the counterexample. Always quote saved text.
    const focus = this.game.evidence?.counter && turns[2] ? 2 : turns.length - 1;
    select(turns[focus], focus);
  }

  show() {
    const active = this.active;
    const finished = !!this.game?.verdict;
    const action = this.find('.debate-action');
    this.find('h3').textContent = active ? '先到这里？' : finished ? debateLabel(this.game) : `和${this.person.zh}辩一场`;
    this.find('p').textContent = active ? '休战后回到普通聊天。想稍后继续，直接关闭对话即可。'
      : finished ? (this.game.evidence ? '引号中是你的原话。未采纳的部分附有建议。' : '本场没有足够的评议数据，已保留对白。')
      : '选一个你愿意捍卫的观点。对方会找出最难回答的反例，你也可以当场改主意。';
    const list = this.find('ol');
    list.replaceChildren();
    const lines = finished ? rubric.map(([key, label, help]) =>
      [label, this.game.evidence?.[key] ? '「' + this.game.evidence[key] + '」' : help]) : stages;
    for (const [title, detail] of lines) {
      const row = document.createElement('li');
      const name = document.createElement('strong');
      name.textContent = title;
      row.append(name, document.createTextNode(detail));
      list.append(row);
    }
    list.hidden = !!active || (finished && !this.game.evidence);
    this.replay();
    this.find('small').textContent = active ? '已保存的发言仍可在历史对白中查看。'
      : finished ? (this.game.evidence ? `采纳 ${Object.keys(this.game.evidence).length} / 3 项　·　选一轮回看原话` : '选一轮回看原话')
      : '给出理由、回应反例、划出边界。三项齐全胜出，两项打平。只评论证是否完整，胜负不扣关系分。';
    const prior = !active && !finished && !this.input.value && this.portrait.turn?.user_message;
    action.textContent = active ? '结束辩论' : finished ? '再辩一场' : prior ? '用上一句立论' : '开始立论';
    this.find('.debate-back').textContent = finished ? '继续聊天' : '返回';
    this.find('.debate-back').onclick = () => {
      if (finished) this.setGame(null);
      this.panel.close();
    };
    action.onclick = () => {
      this.panel.close();
      if (prior) this.input.value = prior;
      this.setGame(active ? null : { round: 0, previous: null });
      if (!document.body.classList.contains('touch')) this.input.focus();
    };
    this.panel.showModal();
    this.panel.scrollTop = 0;
  }

  setGame(game) {
    writePlay('debate/' + this.person.id, game, this.owner);
    this.failed = false;
    this.game = game;
    if (game) this.games.set(this.key, game);
    else this.games.delete(this.key);
    this.render();
  }
}
