import api from '../services/ApiService.js';
import { getCompanionKey } from '../companionKey.js';
import { offerInscription } from '../classes/InscriptionCard.js';
import { setPortrait } from '../classes/SocratesPortrait.js';
import { dailyDilemma } from './dilemmas.js';
import { portraitById } from './philosophers.js';
import { comparison, pairings, positions } from './roundtableData.js';

const guests = [...portraitById.keys()];
const name = who => portraitById.get(who).zh;
const topics = ['普通人该不该躺平？', '朋友犯了错，忠诚意味着替他保密吗？', '如果不必工作，人会更自由吗？'];
const node = (tag, text, cls) => {
  const el = document.createElement(tag);
  el.textContent = text;
  if (cls) el.className = cls;
  return el;
};

export function mountRoundtable(dialog) {
  const find = sel => dialog.querySelector(sel);
  const seats = find('.rt-seats'), status = find('.rt-status'), flow = find('.rt-flow');
  const form = find('.rt-speak'), target = find('select'), message = find('[maxlength="240"][aria-label]');
  const opening = find('.rt-start'), topic = find('#rt-topic');
  const challenge = find('input[type=checkbox]'), auto = find('.rt-auto');
  const selected = new Set(['socrates','marx','nietzsche']);
  const compare = find('.rt-compare');
  let focusIndex = -1;
  let room, choosing = true, busy = false, index = 0, timer, remaining = 0, replay = false;
  let generation = 0;

  function pause() {
    remaining = 0;
    clearTimeout(timer);
    auto.textContent = '再听一圈';
  }

  function paintSeats() {
    dialog.classList.toggle('inviting', choosing);
    seats.replaceChildren();
    for (const who of choosing ? guests : room.guests) {
      const b = node('button', '');
      b.type = 'button';
      b.dataset.seat = who;
      const line = !choosing && room.lines.findLast(t => t.speaker === who);
      const image = new Image();
      image.alt = '';
      setPortrait(image, line?.emotion || 'calm', who);
      const selectedSeat = choosing ? selected.has(who) : target.value === who;
      b.setAttribute('aria-pressed', String(selectedSeat));
      if (!choosing && room.lines.at(-1).speaker === who) b.className = 'latest';
      const label = node('span', name(who));
      const mark = choosing ? (selectedSeat ? String([...selected].indexOf(who)+1) : '') :
        room.ended ? '回看' : selectedSeat ? '已点名' : '点名';
      label.append(node('small', mark));
      b.setAttribute('aria-label', name(who) + ' ' + (mark || '邀请'));
      b.append(image, label);
      b.onclick = () => {
        if (busy) return;
        if (choosing) {
          if (selected.has(who)) selected.delete(who);
          else if (selected.size < 3) selected.add(who);
          else { status.textContent = '三席已满。先点一位已入席的人让座。'; return; }
          status.textContent = selected.size < 2 ? '请至少邀请两位。' : '';
        } else if (room.ended) {
          flow.querySelector('[data-author="' + who + '"]')?.scrollIntoView({block:'nearest'});
        } else {
          pause();
          target.value = target.value === who ? '' : who;
        }
        paintSeats();
        seats.querySelector('[data-seat="' + who + '"]').focus({preventScroll:true});
        if (!choosing && !room.ended) message.focus();
      };
      seats.append(b);
    }
    find('.rt-order').textContent = selected.size ? '发言顺序　' + [...selected].map(name).join(' → ') : '虚位以待';
    for (const [i,b] of [...find('.rt-pairings').children].entries()) {
      b.setAttribute('aria-pressed', String(pairings[i][1].join() === [...selected].join()));
    }
    opening.querySelector('.rt-primary').disabled = busy || selected.size < 2;
  }

  async function note(turn, button) {
    const key = getCompanionKey();
    if (!key) { status.textContent = '浏览器暂时无法保存札记。'; return; }
    const text = ('圆桌 · ' + room.topic.slice(0,50) + '　' + turn.point).slice(0,120);
    if (!window.confirm('存入' + name(turn.speaker) + '的私人札记？\n' + text)) return;
    button.disabled = true;
    try {
      const doc = await api.companion(turn.speaker, key);
      if (!doc.enabled) { status.textContent = '请先与这位哲学家单聊，在札记中开启记忆。'; return; }
      if (!doc.notes.some(n => n.text === text)) {
        if (doc.notes.length >= 5) { status.textContent = '札记已满，请先整理。'; return; }
        await api.companion(turn.speaker, key, {action:'save',revision:doc.revision,text});
      }
      button.textContent = '已记下';
    } catch { status.textContent = '未能记下，请先核对札记。'; }
    finally { button.disabled = false; }
  }

  function render() {
    const ended = room?.ended;
    opening.hidden = !choosing;
    find('.rt-game').hidden = choosing;
    find('.rt-hint').textContent = choosing ? '邀请 2–3 位，按点选顺序发言。再点一次让座。' :
      ended ? '每人保留最后一次立场。可以回看交锋，选一句原话刻在对照石板上。' : '点头像指定回应者。输入时暂停轮流发言。';
    paintSeats();
    if (choosing) { flow.replaceChildren(); return; }
    form.hidden = find('.rt-actions').hidden = ended;
    find('.rt-summary').hidden = !ended;
    find('.rt-review').textContent = replay ? '看分歧' : '回看交锋';
    const summary = ended && !replay;
    find('h3').textContent = (summary ? '分歧一览　·　' : '') + room.topic;
    const old = target.value;
    target.replaceChildren(new Option('依次回应',''), ...room.guests.map(id => new Option(name(id),id)));
    target.value = room.guests.includes(old) ? old : '';
    flow.replaceChildren();
    const latest = positions(room);
    compare.hidden = latest.length < 2;
    const rows = summary ? latest : room.lines;
    for (const t of rows) {
      if (t.player && !summary) flow.append(node('p','我　' + t.player,'rt-me'));
      const row = node('article','');
      row.dataset.author = t.speaker;
      const n = room.lines.indexOf(t);
      row.append(node('strong',name(t.speaker)));
      if (!summary && n) {
        row.append(node('small', t.player ? (t.challenge ? '反驳我的观点' : '回应我的插话') :
          '接过' + name(room.lines[n-1].speaker) + '的话','rt-reply'));
      }
      row.append(node('p',summary ? t.point : t.line));
      const share = node('button','刻入石板');
      share.onclick = () => {
        pause();
        offerInscription({philosopher_id:t.speaker, emotion:t.emotion, user_message:t.player || room.topic,
          assistant_message:t.line,cardHeading:'柱廊圆桌',cardFooter:'与 ' + room.guests.map(name).join(' · ') + ' 同席'});
      };
      row.append(share);
      if (ended && latest.length > 1) {
        const pick = node('button', '', 'rt-pick');
        pick.dataset.index = n;
        pick.onclick = () => {
          focusIndex = n;
          markFocus();
          status.textContent = '已选中' + name(t.speaker) + '的原话，打开观点对照石板即可预览。';
        };
        row.append(pick);
      }
      if (summary) {
        const save = node('button','记入札记');
        save.onclick = () => note(t,save);
        row.append(save,node('small',t.line));
      }
      flow.append(row);
    }
    markFocus();
    flow.scrollTop = summary || ended ? 0 : flow.scrollHeight;
  }

  function markFocus() {
    for (const el of flow.querySelectorAll('.rt-pick')) {
      const chosen = Number(el.dataset.index) === focusIndex;
      el.setAttribute('aria-pressed', String(chosen));
      el.textContent = chosen ? '石板焦点 ✓' : '选作焦点';
    }
  }

  function lock(value) {
    busy = value;
    for (const b of dialog.querySelectorAll('button:not(.rt-close):not(.rt-auto), select, textarea, input[type=checkbox]')) {
      b.disabled = value;
    }
    auto.disabled = value && !remaining;
    opening.querySelector('.rt-primary').disabled = value || selected.size < 2;
  }

  async function request(action, data={}) {
    if (busy) return;
    const ticket = generation;
    let checking = false;
    const revision = room?.revision || 0;
    lock(true);
    status.textContent = action === 'read' ? '正在回到桌边…' : action === 'end' ? '正在收束…' : '正在斟酌回应…';
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(),32000);
    try {
      const result = await api.request('/roundtable','POST',{action,revision,...data},false,controller.signal);
      if (ticket !== generation) return;
      if (result.pending) {
        checking = true;
        status.textContent = '上一位还在回应，正在核对…';
        setTimeout(() => {
          if (dialog.open && ticket === generation) { busy = false; request('read'); }
        }, 900);
        return;
      }
      find('.rt-mode').textContent = result.offline ? '本机模拟 · 不消耗额度' : '最多十二次发言 · 保留 24 小时';
      if (result.notice) { pause(); status.textContent = result.notice; return; }
      room = result.room;
      focusIndex = room?.lines.findLastIndex(t => t.challenge) ?? -1;
      if (room && focusIndex < 0) focusIndex = room.lines.length - 1;
      choosing = !room;
      replay = false;
      if (action === 'speak' && message.value.trim() === data.text) message.value = '';
      if (action !== 'next') { target.value=''; challenge.checked=false; }
      if (action === 'open') { remaining = room.guests.length-1; }
      if (room?.ended || !dialog.open || message.value) pause();
      render();
      status.textContent = !room ? '每人先说一次。议题和发言保留 24 小时，请勿输入隐私。' :
        room.ended ? '本桌已收束 · 只在你确认时记入个人札记。' : '已发言 ' + room.lines.length + ' / 12 次';
      if (remaining > 0) {
        auto.textContent = '暂停轮流发言';
        timer = setTimeout(() => {
          if (dialog.open && remaining > 0 && ticket === generation) {
            remaining--;
            if (!remaining) auto.textContent = '再听一圈';
            request('next');
          }
        },1400);
      }
    } catch {
      if (ticket !== generation) return;
      pause();
      status.textContent = '本次结果尚未确认。';
      const retry = node('button','重新读取');
      retry.onclick = () => request('read');
      status.append(retry);
    } finally {
      clearTimeout(timeout);
      if (ticket === generation && !checking) lock(false);
    }
  }

  find('.rt-close').onclick = () => dialog.close();
  find('.rt-clear').onclick = () => { selected.clear(); paintSeats(); status.textContent='请点选两至三位。'; };
  for (const [title,ids,question] of pairings) {
    const b = node('button',title);
    b.type = 'button';
    b.append(node('small',ids.map(name).join(' · ')));
    b.onclick = () => {
      selected.clear();
      ids.forEach(id => selected.add(id));
      if (topics.includes(topic.value) || pairings.some(p => p[2] === topic.value) || !topic.value.trim()) topic.value = question;
      paintSeats();
      status.textContent = '已安排席位。可编辑议题，或直接开谈。';
    };
    find('.rt-pairings').append(b);
  }
  dialog.addEventListener('close', () => { pause(); generation++; busy = false; });
  find('.rt-presets button').onclick = () => {
    const today = dailyDilemma();
    topic.value = today.scene + ' ' + today.question;
  };
  find('.rt-presets button:last-child').onclick = () => { topic.value = topics[++index % topics.length]; };
  opening.onsubmit = e => {
    e.preventDefault();
    if (selected.size >= 2 && topic.value.trim()) request('open',{text:topic.value.trim(),guests:[...selected]});
  };
  auto.onclick = () => {
    if (remaining) { pause(); return; }
    remaining = room.guests.length-1;
    auto.textContent = '暂停轮流发言';
    request('next');
  };
  message.oninput = pause;
  target.onchange = () => { pause(); paintSeats(); };
  challenge.onchange = pause;
  form.onsubmit = e => {
    e.preventDefault();
    if (!message.value.trim() || busy) return;
    pause();
    request('speak',{text:message.value.trim(),target:target.value,challenge:challenge.checked});
  };
  find('.rt-next').onclick = () => { pause(); request('next'); };
  find('.rt-end').onclick = () => { pause(); request('end'); };
  compare.onclick = () => {
    const card = comparison(room, focusIndex);
    if (card) offerInscription({comparison:card});
  };
  find('.rt-review').onclick = () => { replay=!replay; render(); };
  find('.rt-new').onclick = () => { choosing=true; message.value=''; status.textContent='开始新一桌后会替换上一桌。'; render(); };
  return () => {
    generation++;
    pause();
    busy=false;
    opening.hidden = find('.rt-game').hidden = true;
    seats.replaceChildren();
    find('.rt-hint').textContent = '';
    request('read');
  };
}
