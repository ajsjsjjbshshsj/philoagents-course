import { portraitById } from '../three3d/philosophers.js';

export const emotions = ['calm', 'questioning', 'laughing', 'serious', 'thinking', 'surprised'];
export function portraitURL(emotion, id = 'socrates') {
  const key = emotions.includes(emotion) ? emotion : 'calm';
  return `assets/portraits/${id}/${id}-${key}.${id === 'socrates' ? 'png' : 'jpg'}`;
}

export default class SocratesPortrait {
  constructor(onClose, onSelect, onEmotion) {
    this.onEmotion = onEmotion;
    this.root = document.createElement('section');
    this.root.className = 'socrates';
    this.root.hidden = true;
    this.root.innerHTML = `
      <div class="socrates-frame">
        <div class="socrates-art"></div>
        <div class="socrates-talk">
          <header><span>ΣΩΚΡΑΤΗΣ</span><button type="button" aria-label="离开对话">×</button></header>
          <h2>苏格拉底</h2>
          <div class="socrates-lines" aria-live="polite">
            <button type="button" class="player-line" title="点击对白刻入石板"></button>
            <button type="button" class="sage-line" title="点击对白刻入石板"></button>
          </div>
          <div class="socrates-entry"></div>
        </div>
      </div>`;
    this.root.querySelector('button').onclick = onClose;
    this.root.addEventListener('keydown', event => {
      event.stopPropagation();
      if (event.key === 'Escape') onClose();
    });
    this.player = this.root.querySelector('.player-line');
    this.sage = this.root.querySelector('.sage-line');
    this.entry = this.root.querySelector('.socrates-entry');
    this.player.onclick = this.sage.onclick = () => {
      if (this.turn) onSelect(this.turn);
    };
    document.body.append(this.root);
  }

  open(input, id = 'socrates') {
    const person = portraitById.get(id);
    this.root.querySelector('h2').textContent = person.zh;
    this.root.querySelector('header span').textContent = person.name;
    this.entry.append(input);
    this.root.hidden = false;
    if (this.id !== id) {
      this.id = id;
      const art = this.root.querySelector('.socrates-art');
      art.replaceChildren();
      this.images = emotions.map(emotion => {
        const image = new Image();
        image.alt = '';
        if (id === 'confucius' || id === 'keynes') image.style.transform = 'scale(1.045)';
        image.src = portraitURL(emotion, id);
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
    this.onEmotion?.(selected);
    this.images.forEach(image =>
      image.classList.toggle('active', image.dataset.emotion === selected));
  }

  display(player, sage) {
    this.entry.querySelector('.socrates-choices')?.remove();
    this.turn = null;
    this.player.textContent = player;
    this.sage.textContent = sage;
    const lines = this.sage.parentElement;
    lines.scrollTop = lines.scrollHeight;
  }

  complete(message, result) {
    this.turn = { philosopher_id: this.id, user_message: message, assistant_message: result.response,
      emotion: result.emotion, turn_index: result.turn_index };
    this.change(result.emotion);
  }

  close() {
    this.entry.querySelector('.socrates-choices')?.remove();
    this.root.hidden = true;
    const input = this.entry.querySelector('input');
    if (input) document.body.append(input);
    this.turn = null;
  }

  destroy() {
    this.root.remove();
  }
}
