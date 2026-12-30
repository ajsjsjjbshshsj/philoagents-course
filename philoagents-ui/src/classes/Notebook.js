import ApiService from '../services/ApiService';
import { getCompanionKey } from '../companionKey.js';
import { markLocalProgress, notebookHasSavedProgress } from '../services/recovery.js';

const topics = [
  '你有没有为坚持自己的看法，付出过什么代价？',
  '如果要反驳我刚才的观点，你会举什么例子？',
  '你的想法里，哪一点连你自己也有些怀疑？',
  '我们各退一步，能不能找出一个比原来更好的说法？',
];

function deviceKey() {
  return getCompanionKey();
}

function action(text, fn) {
  const button = document.createElement('button');
  button.type = 'button';
  button.textContent = text;
  button.onclick = fn;
  return button;
}

export class Notebook {
  constructor(portrait, input) {
    this.key = deviceKey();
    this.portrait = portrait;
    this.input = input;
    this.version = 0;
    this.toggle = action('札记', () => this.show());
    this.toggle.className = 'history-toggle book-toggle';
    this.toggle.hidden = !this.key;
    const heading = portrait.root.querySelector('h2');
    const row = document.createElement('div');
    row.className = 'companion-title';
    this.seal = action('', () => this.show());
    this.seal.hidden = true;
    this.ribbon = action('', () => this.show());
    this.ribbon.className = 'question-ribbon';
    this.ribbon.hidden = true;
    heading.before(row);
    row.append(heading, this.seal, this.ribbon);
    portrait.inscribeBtn.before(this.toggle);
    const panel = (this.panel = document.createElement('dialog'));
    panel.className = 'companion-book';
    panel.innerHTML = `
      <header><strong></strong><button type="button" aria-label="合上札记">×</button></header>
      <div class="book-body">
        <section class="unfinished" hidden></section>
        <div class="book-extra"></div>
        <label class="remember"><input type="checkbox"> 允许在今后的对话中引用札记</label>
        <p>只有你写下的内容会收入札记。仅这位哲学家在话题相关时可引用，并随对话发给模型。关闭后保留札记，删除不影响原聊天记录和摘要。</p>
        <ul></ul>
        <form><textarea maxlength="120" rows="2" required placeholder="下次见面，你希望我还记得什么？"></textarea>
          <div><button type="button" class="quote">带入上一句</button><button type="submit">记下</button></div>
        </form>
        <button class="erase" type="button">清空札记</button>
      </div>
      <p role="status"></p>`;
    portrait.root.append(panel);
    this.find = (sel) => panel.querySelector(sel);
    this.find('header button').onclick = () => panel.close();
    panel.onkeydown = (e) => e.stopPropagation();
    this.find('input').onchange = (e) => this.load({ action: e.target.checked ? 'enable' : 'disable' });
    this.find('.quote').onclick = () => {
      this.find('textarea').value = (portrait.turn?.user_message || '').slice(0, 120);
      this.find('textarea').focus();
    };
    this.find('form').onsubmit = (e) => {
      e.preventDefault();
      const text = this.find('textarea').value.trim();
      if (this.doc.notes.length >= 5 && !this.editId) {
        this.find('[role=status]').textContent = '已满五条，请先删除或修改一条';
        return;
      }
      if (text) this.load({ action: 'save', note_id: this.editId, text });
    };
    this.find('.erase').onclick = () => {
      if (confirm('清空与这位哲学家的所有札记和未完问题？')) this.load({ action: 'clear' });
    };
  }

  close() {
    this.version++;
    this.panel.close();
    this.doc = null;
    this.seal.hidden = true;
    this.ribbon.hidden = true;
    this.offer = null;
    this.id = null;
    this.reset();
  }

  reset() {
    this.editId = undefined;
    this.find('textarea').value = '';
    this.find('button[type=submit]').textContent = '记下';
  }

  open(id) {
    this.close();
    this.id = id;
    this.toggle.textContent = '札记';
    if (this.key) this.load();
  }

  show() {
    this.find('strong').textContent = this.portrait.root.querySelector('h2').textContent + ' · 札记';
    this.find('.quote').hidden = !this.portrait.turn?.user_message;
    if (this.doc) this.find('[role=status]').textContent = '';
    this.panel.showModal();
    this.panel.scrollTop = 0;
    if (!this.doc) this.load();
  }

  async load(data = {}) {
    const ticket = ++this.version;
    this.find('.book-body').inert = true;
    this.find('.book-body').hidden = !this.doc;
    const status = this.find('[role=status]');
    status.textContent = '翻阅中…';
    try {
      const doc = await ApiService.companion(this.id, this.key, {
        revision: this.doc?.revision || 0,
        ...data,
      });
      if (ticket !== this.version) return;
      if (!this.doc || doc.revision >= this.doc.revision) this.doc = doc;
      if (notebookHasSavedProgress(this.doc)) markLocalProgress();
      if (doc.pending || ['clear', 'skip'].includes(data.action)) this.offer = null;
      this.reset();
      this.render();
      status.textContent = data.action === 'skip' ? '今天不再提示' : data.action ? '已保存' : '';
    } catch (error) {
      if (ticket !== this.version || (!data.action && this.doc)) return;
      this.doc = null;
      this.offer = null;
      this.ribbon.hidden = true;
      this.find('.book-body').hidden = true;
      status.textContent = error.message.includes('记录已更新')
        ? error.message
        : '暂时无法更新，请合上后重试。';
    }
  }

  complete({ companion, question_offer, question_source }) {
    if (!companion || !this.id || companion.revision < (this.doc?.revision || 0)) return;
    this.offer = question_offer;
    this.offerSource = question_source;
    this.doc = companion;
    if (notebookHasSavedProgress(this.doc) || question_offer) markLocalProgress();
    this.find('[role=status]').textContent = '';
    this.render();
  }

  compose(text) {
    if (this.portrait.inputRow.hidden || this.input.hasAttribute('data-pending')) {
      this.find('[role=status]').textContent = '等这一句说完，再接着聊。';
      return;
    }
    if (this.input.value.trim() && !confirm('替换还没发送的内容？')) return;
    this.panel.close();
    this.input.value = text;
    this.input.dispatchEvent(new Event('input'));
    this.input.focus();
  }

  renderQuestion({ pending }) {
    const section = this.find('.unfinished');
    this.ribbon.hidden = section.hidden = !pending && !this.offer;
    section.replaceChildren();
    if (section.hidden) return;
    const title = pending ? (pending.returning ? '上回留下的一问' : '未完的一问') : '留到明天';
    this.ribbon.textContent = title;
    const quote = document.createElement('blockquote');
    quote.textContent = pending?.text || this.offer;
    const source = pending?.source || this.offerSource;
    section.append(source === 'reflection' ? '留给自己的问题' : title, quote);
    if (pending) {
      section.append(
        action('接着聊', () => this.compose(pending.prefix)),
        action('放下', () => this.load({ action: 'dismiss' })),
      );
    } else {
      section.append(
        action('留到明天', () => this.load({ action: 'pin', text: this.offer })),
        action('今天略过', () => this.load({ action: 'skip', text: this.offer })),
      );
    }
  }

  render() {
    const doc = this.doc;
    const { level, title, points, next } = doc.rapport;
    this.renderQuestion(doc);
    this.seal.hidden = false;
    this.seal.textContent = ['Ⅰ', 'Ⅱ', 'Ⅲ', 'Ⅳ', 'Ⅴ'][level] + ' · ' + title;
    const progress = document.createElement('div');
    progress.textContent = title + ' · ' + points + (next ? '　下一阶段 · ' + next : '');
    const hint = document.createElement('p');
    hint.textContent =
      '认真回应 +1，表达观点 +2，有理由的反驳 +3。每轮取最高，每天最多 24，重复内容不计。';
    this.find('.book-extra').replaceChildren(
      progress,
      hint,
      ...topics.slice(0, level).map((text) => action(text, () => this.compose(text))),
    );
    this.find('.book-body').hidden = false;
    this.find('.book-body').inert = false;
    this.find('input').checked = doc.enabled;
    this.find('form').hidden = !doc.enabled;
    this.find('.erase').hidden = !doc.notes.length && !doc.pending;
    this.find('.quote').hidden = !this.portrait.turn?.user_message;
    this.find('textarea').hidden = false;
    this.find('ul').replaceChildren(
      ...doc.notes.map((note) => {
        const li = document.createElement('li');
        const line = document.createElement('span');
        line.textContent = note.text;
        li.append(line);
        if (doc.enabled)
          li.append(
            action('修改', () => {
              this.editId = note.id;
              this.find('textarea').value = note.text;
              this.find('textarea').focus();
              this.find('button[type=submit]').textContent = '更正';
            }),
          );
        li.append(action('删除', () => this.load({ action: 'delete', note_id: note.id })));
        return li;
      }),
    );
    if (doc.enabled && !this.editId && doc.notes.length >= 5) {
      this.find('textarea').placeholder = '已满五条，请先删除或修改一条';
    } else this.find('textarea').placeholder = '下次见面，你希望我还记得什么？';
  }
}
