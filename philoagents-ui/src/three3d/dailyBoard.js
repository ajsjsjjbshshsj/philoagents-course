import { getPlayerId } from '../playerId.js';
import { readPlay, writePlay } from '../services/playProgress.js';
import { setPortrait } from '../classes/SocratesPortrait.js';
import { offerInscription } from '../classes/InscriptionCard.js';
import { dailyDilemma, dailyGuests, openingDraft } from './dilemmas.js';
import { portraitById } from './philosophers.js';

// Only the current tab's confirmed answers can be compared. Never pass one
// philosopher's reply to a different conversation.
export function dailyBoard(panel, hasDraft, visit) {
  const find = selector => panel.querySelector(selector);
  const choices = find('#daily-choices');
  const people = find('#daily-people');
  const hint = find('#daily-hint');
  const review = find('#daily-review');
  const next = find('#daily-next');
  let page;
  function save() {
    const { topic, choice, group, answers, player } = page;
    const rows = Array.from(answers, ([i, map]) => [i, [...map]]);
    writePlay('daily', { day: topic.day, title: topic.title, choice, group, rows }, player);
  }
  function currentPage() {
    const topic = dailyDilemma();
    const player = getPlayerId();
    if (page?.topic.day === topic.day && page.player === player) return page;
    page = { topic, player, choice: null, group: 0, answers: new Map() };
    const old = readPlay('daily');
    if (old?.day === topic.day && old.title === topic.title) {
      if (Number.isInteger(old.choice) && topic.choices[old.choice]) page.choice = old.choice;
      if (Number.isInteger(old.group) && old.group >= 0 && old.group < 4) page.group = old.group;
      if (Array.isArray(old.rows)) for (const row of old.rows) {
        if (!Array.isArray(row) || !topic.choices[row[0]] || !Array.isArray(row[1])) continue;
        const turns = row[1].filter(pair => Array.isArray(pair) && portraitById.has(pair[0]) &&
          ['message','reply','stance','claim'].every(k => typeof pair[1]?.[k] === 'string'));
        if (turns.length) page.answers.set(row[0], new Map(turns));
      }
    } else save();
    return page;
  }
  next.onclick = () => {
    page.group = (page.group + 1) % 4;
    save();
    showGuests();
  };
  review.ontoggle = () => {
    if (review.open) review.scrollIntoView({ block: 'nearest' });
  };

  function showReplies() {
    const replies = page.answers.get(page.choice);
    review.open = false;
    review.hidden = !replies?.size;
    const body = review.querySelector('div');
    body.replaceChildren();
    if (review.hidden) return;
    review.querySelector('summary').textContent = `回看这个选择下的回答（${replies.size}） · 本标签页今日有效`;
    for (const [id, turn] of replies) {
      const column = document.createElement('article');
      const message = document.createElement('p');
      message.textContent = turn.message;
      const name = document.createElement('strong');
      name.textContent = portraitById.get(id).zh;
      const actions = document.createElement('div');
      actions.className = 'daily-actions';
      const share = document.createElement('button');
      share.textContent = '立场卡';
      share.onclick = () => offerInscription({
        philosopher_id: id, emotion: turn.emotion, user_message: turn.stance,
        assistant_message: turn.reply, cardHeading: page.topic.title,
        cardFooter: '今日一问  ·  ' + page.topic.date,
      });
      const challenge = document.createElement('button');
      challenge.textContent = '用这句辩一场';
      challenge.onclick = () => choose(portraitById.get(id), turn);
      actions.append(share, challenge);
      column.append(message, name, turn.reply, actions);
      body.append(column);
    }
  }

  function refresh() {
    const ready = page.choice !== null;
    for (const button of people.children) {
      button.disabled = !ready;
      const guest = button.dataset.guest;
      button.querySelector('small').textContent = page.answers.get(page.choice)?.has(guest)
        ? '已聊过 · 可再问' : button.dataset.angle;
    }
    hint.textContent = ready ? '选一位去聊，发出前还可以改。' : '先选一个最接近你想法的回答。';
    showReplies();
  }

  function choose(person, challenge) {
    const { choice, topic } = page;
    if (hasDraft(person.id)) {
      hint.textContent = `与${person.zh}还有没说完的话。`;
      const resume = document.createElement('button');
      resume.textContent = '先去看看 →';
      resume.onclick = () => {
        panel.close();
        visit(person);
      };
      hint.append(resume);
      hint.scrollIntoView({ block: 'nearest' });
      return;
    }
    panel.close();
    if (challenge) {
      visit(person, { text: challenge.claim, challenge: true });
      return;
    }
    const text = openingDraft(topic, choice, person.id);
    visit(person, { text, day: topic.day, choice });
  }

  function record(turn, result) {
    const { topic, answers, player } = currentPage();
    const { choice, day, text } = turn.topic;
    if (player !== turn.player || topic.day !== day || !topic.choices[choice]) return;
    const message = turn.message;
    const unchanged = message === text;
    if (!answers.has(choice)) answers.set(choice, new Map());
    answers.get(choice).set(turn.npc.id, {
      message, reply: result.response, emotion: result.emotion,
      stance: unchanged ? topic.choices[choice] : message,
      claim: unchanged ? `${topic.scene} 我的主张是：${topic.choices[choice]}` : message,
    });
    save();
  }

  function prepare() {
    const { topic } = currentPage();
    find('.daily-date span').textContent = topic.date;
    find('#daily-title').textContent = topic.title;
    find('#daily-scene').textContent = topic.scene;
    const question = document.createElement('legend');
    question.textContent = topic.question;
    choices.replaceChildren(question);
    topic.choices.forEach((text, i) => {
      const label = document.createElement('label');
      const radio = document.createElement('input');
      radio.type = 'radio';
      radio.name = 'daily-stance';
      radio.checked = page.choice === i;
      radio.onchange = () => {
        page.choice = i;
        save();
        refresh();
      };
      label.append(radio, text);
      choices.append(label);
    });
    showGuests();
  }

  function showGuests() {
    people.replaceChildren();
    next.textContent = `换一组  ${page.group + 1} / 4  →`;
    const start = page.group * 3;
    for (const [id, angle] of dailyGuests(page.topic).slice(start, start + 3)) {
      const person = portraitById.get(id);
      const button = document.createElement('button');
      button.type = 'button';
      button.dataset.guest = id;
      button.dataset.angle = angle;
      const image = new Image();
      image.alt = '';
      image.onerror = () => { image.hidden = true; };
      setPortrait(image, 'calm', id);
      const title = document.createElement('span');
      title.append(person.zh, document.createElement('small'));
      button.append(image, title);
      button.onclick = () => choose(person);
      people.append(button);
    }
    refresh();
  }
  return { prepare, record };
}
