import { portraitById } from '../three3d/philosophers.js';
import { watchDialogueViewport } from './dialogueViewport.js';

export const emotions = ['calm', 'questioning', 'laughing', 'serious', 'thinking', 'surprised'];
let preferWebP = true;
export function portraitURL(emotion, id = 'socrates') {
  const key = emotions.includes(emotion) ? emotion : 'calm';
  if (preferWebP && id === 'socrates' && key === 'calm') {
    return 'assets/portraits/socrates/socrates-calm.webp';
  }
  return `assets/portraits/${id}/${id}-${key}.${id === 'socrates' ? 'png' : 'jpg'}`;
}

// Share the same in-flight request between the WebGL texture, directory,
// dialogue and inscription. A failed format is skipped for this page only.
let calmImage;
export function loadPortrait(emotion, id) {
  const url = portraitURL(emotion, id);
  const featured = id === 'socrates' && emotion === 'calm';
  if (featured && calmImage) return calmImage;
  const image = new Image();
  if (featured) image.fetchPriority = 'high';
  const ready = new Promise((resolve, reject) => {
    image.onload = () => resolve(image);
    image.onerror = () => {
      if (featured && image.src.endsWith('.webp')) {
        preferWebP = false;
        image.src = portraitURL(emotion, id);
      } else {
        if (featured) calmImage = undefined;
        reject(new Error('Portrait unavailable'));
      }
    };
    image.src = url;
  });
  if (featured) calmImage = ready;
  return ready;
}

export function setPortrait(image, emotion, id) {
  if (id !== 'socrates' || emotion !== 'calm') {
    image.src = portraitURL(emotion, id);
    return;
  }
  loadPortrait(emotion, id).then(loaded => { image.src = loaded.src; }, () => image.onerror());
}

// Clip only the unfinished bottom line, without changing scrollHeight or the scroll anchor.
export function readingEdge(height, remaining, offset, step) {
  if (remaining <= 1 || !(step > 0) || height - offset < step) return 0;
  const cut = (height - offset) % step;
  return cut < 1 || step - cut < 1 ? 0 : Math.ceil(cut);
}

export default class SocratesPortrait {
  constructor(onClose, onSelect, onEmotion, onSend) {
    this.onEmotion = onEmotion;
    this.root = document.createElement('section');
    this.root.className = 'socrates';
    this.root.hidden = true;
    this.root.innerHTML = `
      <div class="socrates-frame">
        <div class="socrates-art"></div>
        <div class="socrates-talk">
          <header><span>柱廊对话</span><button type="button" class="inscribe-toggle" hidden>刻石</button><button type="button" class="close-btn" aria-label="离开对话">×</button></header>
          <h2>苏格拉底</h2>
          <div class="socrates-lines" aria-live="polite">
            <button type="button" class="player-line" title="点击对白刻入石板"></button>
            <button type="button" class="sage-line" title="点击对白刻入石板"></button>
          </div>
          <button class="socrates-more" type="button" hidden>继续阅读 ↓</button>
          <div class="socrates-entry">
            <div class="socrates-input-row" hidden>
              <button type="button" class="socrates-send">发送</button>
            </div>
          </div>
        </div>
      </div>`;
    this.root.querySelector('.close-btn').onclick = onClose;
    this.inscribeBtn = this.root.querySelector('.inscribe-toggle');
    this.inscribeBtn.onclick = () => { if (this.turn) onSelect(this.turn); };
    this.root.addEventListener('keydown', event => {
      event.stopPropagation();
      if (event.key === 'Escape') onClose();
    });
    this.player = this.root.querySelector('.player-line');
    this.sage = this.root.querySelector('.sage-line');
    this.entry = this.root.querySelector('.socrates-entry');
    this.inputRow = this.root.querySelector('.socrates-input-row');
    this.sendBtn = this.root.querySelector('.socrates-send');
    this.sendBtn.onclick = () => onSend?.();
    this.player.onclick = this.sage.onclick = () => {
      if (this.turn) onSelect(this.turn);
    };
    document.body.append(this.root);
    const lines = this.sage.parentElement;
    const more = this.root.querySelector('.socrates-more');
    const refresh = () => {
      if (!lines.clientHeight) return;
      const height = lines.clientHeight;
      const overflow = lines.scrollHeight - height;
      const remaining = overflow - lines.scrollTop;
      more.hidden = overflow <= 1;
      more.textContent = remaining <= 1 ? '返回开头 ↑' : '继续阅读 ↓';
      const bottom = lines.getBoundingClientRect().top + height;
      const last = this.sage.textContent && this.sage.getBoundingClientRect().top < bottom
        ? this.sage : this.player;
      const offset = last.getBoundingClientRect().top - (bottom - height);
      const step = parseFloat(getComputedStyle(last).lineHeight);
      const cut = readingEdge(height, remaining, offset, step);
      lines.style.clipPath = cut ? 'inset(0 0 ' + cut + 'px)' : '';
      more.onclick = () => {
        lines.scrollTop = remaining <= 1 ? 0 : lines.scrollTop + Math.max(1, height - cut - step);
      };
    };
    lines.addEventListener('scroll', refresh, { passive: true });
    const observer = new ResizeObserver(() => requestAnimationFrame(refresh));
    for (const el of [lines, this.sage, this.player]) observer.observe(el);
  }

  setInputVisible(visible) {
    this.inputRow.hidden = !visible;
  }

  syncInscribe() {
    const canInscribe = !!this.turn?.assistant_message;
    this.inscribeBtn.hidden = !canInscribe;
    for (const line of [this.sage, this.player]) {
      line.title = canInscribe ? '点击对白刻入石板' : '';
      line.setAttribute('aria-disabled', String(!canInscribe));
    }
  }

  open(input, id = 'socrates') {
    const person = portraitById.get(id);
    this.root.querySelector('h2').textContent = person.zh;
    this.root.querySelector('header span').textContent = '与' + person.zh + '对话';
    this.inputRow.prepend(input);
    this.setInputVisible(false);
    this.root.hidden = false;
    this.stopViewport ??= watchDialogueViewport(this.root);
    if (this.id !== id) {
      this.id = id;
      const art = this.root.querySelector('.socrates-art');
      art.replaceChildren();
      this.images = emotions.map(emotion => {
        const image = new Image();
        image.alt = '';
        if (id === 'confucius' || id === 'keynes') image.style.transform = 'scale(1.045)';
        image.onload = () => {
          if (this.id === id && this.selected === emotion) this.showImage(emotion);
        };
        image.onerror = () => {
          image.hidden = true;
          if (this.id !== id || this.selected !== emotion) return;
          const backup = emotion === 'calm' ? 'questioning' : 'calm';
          if (!this.images.find(item => item.dataset.emotion === backup).hidden) this.change(backup);
        };
        image.dataset.emotion = emotion;
        art.append(image);
        return image;
      });
    }
    this.change('calm');
    this.display('', '…');
  }

  change(emotion) {
    const selected = emotions.includes(emotion) ? emotion : 'calm';
    this.selected = selected;
    this.onEmotion?.(selected);
    const target = this.images.find(image => image.dataset.emotion === selected);
    if (target.hidden) {
      const backup = this.images.find(item => !item.hidden && item.naturalWidth);
      if (backup) this.showImage(backup.dataset.emotion);
      return;
    }
    if (!target.src) setPortrait(target, selected, this.id);
    this.showImage(target.naturalWidth ? selected : 'calm');
  }

  showImage(selected) {
    this.images.forEach(image =>
      image.classList.toggle('active', image.dataset.emotion === selected));
  }

  display(player, sage) {
    this.entry.querySelector('.socrates-choices')?.remove();
    this.turn = null;
    this.syncInscribe();
    const newTurn = this.player.textContent !== player || !sage;
    this.player.textContent = player;
    this.sage.textContent = sage;
    const lines = this.sage.parentElement;
    // A long answer must not scroll the question off-screen or fight manual scrolling.
    if (newTurn) lines.scrollTop = 0;
  }

  complete(message, result) {
    this.turn = { philosopher_id: this.id, user_message: message, assistant_message: result.response,
      emotion: result.emotion, turn_index: result.turn_index };
    this.syncInscribe();
    this.change(result.emotion);
  }

  close() {
    this.stopViewport?.();
    this.stopViewport = null;
    this.entry.querySelector('.socrates-choices')?.remove();
    this.setInputVisible(false);
    this.root.hidden = true;
    const input = this.entry.querySelector('input');
    if (input) document.body.append(input);
    this.turn = null;
    this.syncInscribe();
  }

  destroy() {
    this.stopViewport?.();
    this.root.remove();
  }
}
