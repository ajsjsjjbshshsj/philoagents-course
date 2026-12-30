import { track } from '../services/trialEvents.js';
import { portraitById } from '../three3d/philosophers.js';
import { loadPortrait } from './SocratesPortrait.js';

const serif = '"Songti SC", "STSong", "SimSun", serif';
const width = 1080;
const height = 1440;

// Iterate code points so a line break cannot split a surrogate pair.
export function wrapText(text, measure, maxWidth, maxLines) {
  const lines = [''];
  for (const char of text.replace(/\r/g, '').trim()) {
    const i = lines.length - 1;
    if (char !== '\n' && measure(lines[i] + char) <= maxWidth) {
      lines[i] += char;
    } else if (lines.length === maxLines) {
      let last = Array.from(lines[i]);
      while (last.length && measure(last.join('') + '…') > maxWidth) last.pop();
      lines[i] = last.join('') + '…';
      break;
    } else if (char !== '\n' && /[，。！？、；：”」』）》…]/u.test(char)) {
      // Keep closing punctuation with its preceding glyph, including paired marks.
      const glyphs = Array.from(lines[i]);
      let split = glyphs.length - 1;
      while (split > 0 && /[，。！？、；：”」』）》…]/u.test(glyphs[split])) split--;
      const next = glyphs.slice(split).join('') + char;
      if (split > 0 && measure(next) <= maxWidth) {
        lines[i] = glyphs.slice(0, split).join('');
        lines.push(next);
      } else lines.push(char);
    } else {
      lines.push(char === '\n' ? '' : char);
    }
  }
  return lines;
}

export async function drawCard(canvas, turn, hidePlayer) {
  const person = portraitById.get(turn.philosopher_id || 'socrates');
  const image = await loadPortrait(turn.emotion || 'calm', person.id);
  await Promise.all([image.decode(), document.fonts.ready]);
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext('2d');
  ctx.fillStyle = '#1a1410';
  ctx.fillRect(0, 0, width, height);
  // All six art plates have the eyes roughly a third of the way down.
  ctx.drawImage(image, 0, -76, width, image.naturalHeight * width / image.naturalWidth);
  const shade = ctx.createLinearGradient(0, 0, 0, height);
  shade.addColorStop(0, 'rgba(23,16,10,.42)');
  shade.addColorStop(.21, 'rgba(23,16,10,0)');
  shade.addColorStop(.4, 'rgba(23,16,10,.08)');
  shade.addColorStop(.65, 'rgba(23,16,10,.86)');
  shade.addColorStop(.9, '#171310');
  ctx.fillStyle = shade;
  ctx.fillRect(0, 0, width, height);
  ctx.strokeStyle = '#dfc29499';
  ctx.lineWidth = 2;
  ctx.strokeRect(32, 32, width - 64, height - 64);
  ctx.fillStyle = '#fff2d9';
  ctx.font = '27px Georgia, serif';
  ctx.fillText('P H I L O A G E N T S', 80, 104);
  if (turn.cardHeading) {
    ctx.save();
    ctx.textAlign = 'right';
    ctx.font = '38px ' + serif;
    ctx.shadowColor = '#211608';
    ctx.shadowBlur = 12;
    ctx.fillText(turn.cardHeading, 996, 106, 550);
    ctx.restore();
  }

  const measure = line => ctx.measureText(line).width;
  const user = hidePlayer ? '' : (turn.user_message || '');
  ctx.font = '32px ' + serif;
  const player = user ? wrapText('我   /   ' + user, measure, 908, 2) : [];
  let size = 62;
  let lines;
  const available = 545 - player.length * 46;
  do {
    ctx.font = size + 'px ' + serif;
    lines = wrapText(turn.assistant_message, measure, 908, Math.floor(available / (size * 1.43)));
    if (!lines.at(-1).endsWith('…') || size <= 38) break;
    size -= 4;
  } while (true);

  // Anchor the exchange above the colophon, keeping the face clear on short turns.
  let y = 1240 - (lines.length - 1) * size * 1.43;
  ctx.fillStyle = '#fff4de';
  for (const [i, line] of lines.entries()) ctx.fillText(line, 84, y + i * size * 1.43);
  ctx.font = '32px ' + serif;
  ctx.fillStyle = '#e7d8c0';
  y -= size + 36 + Math.max(0, player.length - 1) * 46;
  for (const [i, line] of player.entries()) ctx.fillText(line, 86, y + i * 46);

  ctx.fillStyle = '#d2b07c';
  ctx.fillRect(84, 1294, 912, 2);
  ctx.font = '31px ' + serif;
  ctx.fillText(`${person.zh}    /    ${person.name}`, 84, 1360);
  ctx.textAlign = 'right';
  ctx.font = '26px ' + serif;
  const index = turn.turn_index;
  const label = index ? '第 ' + index + ' 轮交谈' : turn.kind === 'opening' ? '初见' : '交谈片段';
  ctx.fillText(turn.cardFooter || label, 996, 1360, 466);
}

// A single downloadable print. No extra model call or private notebook lookup.
async function drawComparison(canvas, table, hideTopic) {
  const portraits = await Promise.all(table.seats.map(t => loadPortrait(t.emotion, t.speaker)));
  await Promise.all([document.fonts.ready, ...portraits.map(image => image.decode())]);
  canvas.width = width;
  canvas.height = height;
  const c = canvas.getContext('2d');
  const gold = '#d9b67a', ink = '#fff1d9';
  const bg = c.createLinearGradient(0,0,750,height);
  bg.addColorStop(0,'#233f3e');
  bg.addColorStop(.53,'#182929');
  bg.addColorStop(1,'#161816');
  c.fillStyle = bg;
  c.fillRect(0,0,width,height);
  c.strokeStyle = '#dabb826e';
  c.lineWidth = 2;
  c.strokeRect(32,32,1016,1376);
  const rule = y => { c.fillStyle='#dabc7966'; c.fillRect(78,y,924,2); };
  const caption = (text,x,y,size,align='left') => {
    c.font = size+'px Georgia,'+serif;
    c.textAlign=align;
    c.fillStyle=gold;
    c.fillText(text,x,y);
  };
  function block(text,x,center,w,h,max,min) {
    let lines, size=max;
    const clean = text.replace(/\s+/gu,' ').trim();
    for (;size>=min;size-=2) {
      c.font = size+'px '+serif;
      lines=wrapText(clean,s=>c.measureText(s).width,w,Math.max(1,Math.floor(h/(size*1.36))));
      if (lines.join('')===clean || size<=min) break;
    }
    c.fillStyle=ink;
    c.textAlign='left';
    const first=center-(lines.length-1)*size*.68+size*.34;
    lines.forEach((line,i)=>c.fillText(line,x,first+i*size*1.36,w));
  }
  caption('P H I L O A G E N T S',78,102,26);
  caption('柱 廊 圆 桌    /    观 点 对 照',1002,104,26,'right');
  rule(138);
  block(hideTopic?'同席而谈，各有所见。':table.topic,78,242,924,180,58,38);
  const step = 688 / portraits.length;
  table.seats.forEach((seat,i) => {
    const img=portraits[i], y=346+step*i, w=214, h=step-24;
    const scale = Math.max(w/img.naturalWidth,h/img.naturalHeight);
    const sw = w/scale, sh = h/scale;
    c.drawImage(img,(img.naturalWidth-sw)/2,(img.naturalHeight-sh)*.24,sw,sh,78,y,w,h);
    c.strokeStyle='#c4a2659c';
    c.strokeRect(78,y,w,h);
    const inset = (h-195)/2;
    caption('0'+(i+1)+'    /    '+portraitById.get(seat.speaker).zh,330,y+inset+33,31);
    block(seat.point,330,y+inset+116,665,148,44,34);
    if (i<portraits.length-1) {
      c.fillStyle='#dabb824d';
      c.fillRect(330,y+h+11,670,1);
    }
  });
  rule(1044);
  caption('交 锋 原 话     /     '+portraitById.get(table.speaker).zh,78,1105,30);
  block(table.line,78,1232,924,220,44,26);
  caption('游 戏 对 话    ·    AI 演 绎',78,1370,23);
  caption('你 会 站 在 哪 一 边 ？',1002,1370,25,'right');
}

export function offerInscription(turn) {
  if ((!turn?.assistant_message && !turn?.comparison) || document.querySelector('.inscription')) return;
  const table = turn.comparison;
  const dialog = document.createElement('dialog');
  dialog.className = 'inscription';
  dialog.setAttribute('aria-label', '对话石板');
  dialog.innerHTML = [
    '<canvas hidden aria-label="石板预览"></canvas>',
    '<img class="inscription-preview" hidden alt="对话石板预览">',
    '<p class="inscription-tip" hidden>长按图片可保存至相册</p>',
    '<label hidden><input type="checkbox"> 隐藏我的原话</label>',
    '<p role="status" hidden></p>',
    '<div><button class="engrave">刻入石板</button>',
    '<a hidden download="philoagents-socrates.png">保存图片</a>',
    '<button class="cancel">返回</button></div>'
  ].join('');
  const canvas = dialog.querySelector('canvas');
  const previewImg = dialog.querySelector('.inscription-preview');
  const tip = dialog.querySelector('.inscription-tip');
  const toggle = dialog.querySelector('input');
  const make = dialog.querySelector('.engrave');
  const save = dialog.querySelector('a');
  save.download = `philoagents-${turn.philosopher_id || 'socrates'}.png`;
  if (table) {
    save.download = 'philoagents-roundtable.png';
    dialog.setAttribute('aria-label','观点对照石板');
    toggle.parentElement.lastChild.textContent = ' 隐藏议题';
    make.textContent = '生成对照石板';
  }
  const status = dialog.querySelector('p[role="status"]');
  let url;
  let file;
  const share = document.createElement('button');
  share.textContent = '分享图片';
  share.hidden = true;
  save.after(share);
  save.onclick = () => track('save_click');
  share.onclick = async () => {
    if (!file) return;
    track('share_click');
    try {
      await navigator.share({files: [file]});
      track('share_resolved');
    } catch (error) {
      if (error.name !== 'AbortError') {
        status.textContent = '暂时无法分享，请先保存图片。';
        status.hidden = false;
      }
    }
  };
  async function preview() {
    make.disabled = toggle.disabled = true;
    share.hidden = save.hidden = true;
    previewImg.hidden = true;
    tip.hidden = true;
    status.hidden = true;
    try {
      if (table) await drawComparison(canvas,table,toggle.checked);
      else await drawCard(canvas, turn, toggle.checked);
      const blob = await new Promise(resolve => canvas.toBlob(resolve, 'image/png'));
      if (!dialog.open) return;
      if (!blob) throw new Error('PNG export failed');
      if (!url) track('card');
      if (url) URL.revokeObjectURL(url);
      url = URL.createObjectURL(blob);
      previewImg.src = url;
      save.href = url;
      previewImg.hidden = save.hidden = false;
      tip.hidden = !document.body.classList.contains('touch');
      make.hidden = true;
      if (navigator.share && navigator.canShare && typeof File === 'function') {
        try {
          file = new File([blob], save.download, {type: 'image/png'});
          share.hidden = !navigator.canShare({files: [file]});
        } catch { share.hidden = true; }
      }
      toggle.parentElement.hidden = !table && !turn.user_message;
    } catch {
      status.textContent = '图片加载失败，请重试。';
      status.hidden = make.hidden = false;
    } finally {
      make.disabled = toggle.disabled = false;
    }
  }
  make.onclick = preview;
  toggle.onchange = preview;
  dialog.querySelector('.cancel').onclick = () => dialog.close();
  dialog.addEventListener('keydown', event => event.stopPropagation());
  dialog.onclose = () => {
    if (url) URL.revokeObjectURL(url);
    dialog.remove();
  };
  document.body.append(dialog);
  dialog.showModal();
  if (table) preview();
}
