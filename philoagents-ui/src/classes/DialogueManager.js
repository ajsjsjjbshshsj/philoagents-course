import { classify, deliver } from '../services/turnDelivery.js';
import { getPlayerId } from '../playerId.js';
import { readPlay, writePlay } from '../services/playProgress.js';
import { markLocalProgress } from '../services/recovery.js';
import { Notebook } from './Notebook';
import { Debate } from './Debate';
import { track } from '../services/trialEvents.js';
import { createHistoryPanel } from '../chatHistory';
import ApiService from '../services/ApiService';
import WebSocketApiService from '../services/WebSocketApiService';
import SocratesPortrait from './SocratesPortrait';
import { showOpening } from '../socratesOpening';
import { offerInscription } from './InscriptionCard';
class DialogueManager {
  constructor(scene, { onClose, onEmotion, inlineHistory = false } = {}) {
    this.onClose = onClose;
    this.onEmotion = onEmotion;
    this.inlineHistory = inlineHistory;
    // Core properties
    this.scene = scene;
    this.dialogueBox = null;
    this.activePhilosopher = null;
    
    // State management
    this.isTyping = false;
    this.isStreaming = false;
    this.currentMessage = '';
    this.streamingText = '';
    
    // Cursor properties
    this.cursorBlinkEvent = null;
    this.cursorVisible = true;
    
    // Connection management
    this.hasSetupListeners = false;
    this.dialogueId = 0;
    // Only daily and debate requests have a resumable tab record.
    this.pendingTurns = new Map();
    // An unsaved turn no longer has a pending receipt, but its editable text
    // still belongs to this player and speaker. Keep it only in this tab.
    this.drafts = new Map();
  }

  // === Initialization ===

  initialize(dialogueBox) {

    this.dialogueBox = dialogueBox;
    if(!this.hasSetupListeners)
    {
      if (this.scene.input?.keyboard) this.setupKeyboardListeners();
      this.createChineseInput();
      this.history = createHistoryPanel(this.scene, this.inlineHistory ? this.portrait.root : null);
      if (this.inlineHistory) {
        // Handle the top panel before input, portrait or roaming Escape handlers.
        const dismiss = event => {
          if (event.key !== 'Escape' || event.isComposing || this.portrait.root.hidden ||
              this.debate.panel.open || document.querySelector('.inscription[open]')) return;
          if (this.book.panel.open) this.book.panel.close();
          else if (this.history.isOpen()) this.history.hide();
          else return;
          event.preventDefault();
          event.stopPropagation();
        };
        window.addEventListener('keydown', dismiss, true);
        this.scene.events?.once('shutdown', () => window.removeEventListener('keydown', dismiss, true));
      }
      this.hasSetupListeners = true;
    }

  }

  createChineseInput() {
    // 使用浏览器原生输入框，而不是 Phaser DOM
    const input = document.createElement('input');

    input.id = 'philo-chat-input';
    input.type = 'text';
    input.enterKeyHint = 'send';
    input.placeholder = document.body.classList.contains('touch')
      ? '输入中文与哲学家交谈'
      : '请输入中文，按回车发送';
    input.maxLength = 1000;
    input.autocomplete = 'off';

    Object.assign(input.style, {
      position: 'fixed',
      left: '50%',
      bottom: '12%',
      transform: 'translateX(-50%)',
      width: 'min(700px, 85vw)',
      height: '46px',
      padding: '8px 12px',
      boxSizing: 'border-box',
      fontSize: '20px',
      fontFamily: 'Microsoft YaHei, Arial, sans-serif',
      background: '#ffffff',
      color: '#111111',
      border: '2px solid #4a90e2',
      borderRadius: '8px',
      zIndex: '9999',
      display: 'none',
      outline: 'none'
    });

    document.body.appendChild(input);
    this.chatInput = input;

    let composing = false;
    let lastCompositionEnd = 0;

    const sendCurrent = async () => {
      if (composing || Date.now() - lastCompositionEnd < 100) return;
      if (!this.isTyping || this.isStreaming) return;
      const pending = this.pendingTurn();
      if (pending) return this.handleWebSocketMessage(pending);
      const message = input.value.trim();
      if (!message) return;
      await this.submitMessage(message);
    };

    this.portrait = new SocratesPortrait(() => this.closeDialogue(), offerInscription, this.onEmotion, sendCurrent);

    if (this.inlineHistory) {
      this.book = new Notebook(this.portrait, input);
      this.debate = new Debate(this.portrait, input, () => this.history.hide());
    }
    input.addEventListener('input', () => {
      const pending = this.pendingTurn();
      if (pending && this.isTyping) pending.draft = input.value;
      if (this.topic && this.isTyping && !pending) this.previewTopic();
      if (this.isTyping) this.savePlayInput();
    });
    input.addEventListener('compositionstart', () => {
      composing = true;
    });

    input.addEventListener('compositionend', () => {
      composing = false;
      lastCompositionEnd = Date.now();
    });

    input.addEventListener('keydown', async (event) => {
      // 不让输入框里的按键传给游戏
      event.stopPropagation();

      // 输入法正在选词时，不触发游戏操作
      if (composing || event.isComposing || event.keyCode === 229) {
        return;
      }

      if (event.key === 'Escape') {
        event.preventDefault();
        this.closeDialogue();
        return;
      }

      if (event.key === 'Enter') {
        event.preventDefault();
        await sendCurrent();
      }
    });

    // 离开游戏场景时清理输入框
    this.scene.events?.once('shutdown', () => {
      this.closeDialogue();
      this.portrait.destroy();
      input.remove();
      this.chatInput = null;
    });
  }

  setupKeyboardListeners() {
  this.scene.input.keyboard.on('keydown-SPACE', () => {
    if (this.isStreaming) {
      this.skipStreaming();
    }
  });
}

  // === Input Handling ===
  
  async submitMessage(message) {
    if (!this.isTyping || this.isStreaming || !message.trim()) return;
    this.currentMessage = message;
    this.isTyping = false;
    this.portrait.setInputVisible(false);
    this.chatInput.style.display = 'none';
    this.chatInput.blur();
    await this.handleEnterKey();
  }

  async handleEnterKey() {
    if (this.currentMessage.trim() !== '') {
      this.dialogueBox?.show('...', true);
      this.stopCursorBlink();
      
      if (this.activePhilosopher.defaultMessage) {
        await this.handleDefaultMessage();
      } else {
        return this.handleWebSocketMessage();
      }
      
      this.currentMessage = '';
      this.isTyping = false;
    } else if (!this.isTyping) {
      this.restartTypingPrompt();
    }
  }

  // === Message Processing ===
  
  async handleDefaultMessage() {
    const apiResponse = this.activePhilosopher.defaultMessage;
    this.dialogueBox.show('', true);
    await this.streamText(apiResponse);
  }

  pendingTurn() {
    const turn = this.pendingTurns.get(this.activePhilosopher?.id);
    return turn && turn.player === getPlayerId() ? turn : null;
  }

  hasUnfinishedTurn(id) {
    const player = getPlayerId();
    return this.pendingTurns.get(id)?.player === player || this.drafts.get(id)?.player === player ||
      !!this.playInput(id);
  }

  playInput(id) {
    if (!this.debate) return;
    const item = readPlay('input/' + id);
    if (!item || typeof item.text !== 'string' || item.text.length > 1000) return;
    if (item.request && typeof item.message === 'string' &&
        /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(item.request)) return item;
    if (item.topic?.day === Math.floor((Date.now() + 28800000) / 86400000) ||
        (!item.topic && this.debate.ongoing(id))) return { text: item.text, topic: item.topic };
  }

  savePlayInput() {
    if (!this.debate || !this.activePhilosopher) return;
    const id = this.activePhilosopher.id;
    const pending = this.pendingTurn();
    let record = null;
    if (pending && (pending.debate || pending.topic)) {
      const { message, request, topic, debate, draft } = pending;
      record = { message, request, topic, debate, text: draft ?? message };
    } else if (!pending && this.chatInput.value && (this.debate.active || this.topic)) {
      record = { text: this.chatInput.value, topic: this.topic };
    }
    writePlay('input/' + id, record, this.debate.owner);
  }

  restorePlayInput(npc) {
    const player = getPlayerId();
    if (this.pendingTurn() || this.drafts.get(npc.id)?.player === player) return;
    const item = this.playInput(npc.id);
    if (!item) return;
    if (item.request) {
      // The original socket may already have committed. Only look up its receipt.
      this.pendingTurns.set(npc.id, { ...item, draft: item.text, npc, player });
    } else {
      this.drafts.set(npc.id, { ...item, player });
    }
  }

  previewTopic() {
    this.portrait.display('今日一问 · 草稿，发送前可以修改', this.chatInput.value);
  }

  async handleWebSocketMessage(check) {
    const id = this.dialogueId;
    const npc = this.activePhilosopher;
    const turn = check || {
      npc, message: this.currentMessage, key: this.book?.key,
      player: getPlayerId(), request: crypto.randomUUID(),
      topic: this.topic,
      debate: this.debate?.request(),
    };
    this.topic = turn.topic;
    const current = () => id === this.dialogueId && this.pendingTurn() === turn;
    this.pendingTurns.set(npc.id, turn);
    this.savePlayInput();
    this.drafts.delete(npc.id);
    if (this.inlineHistory) this.history.hide();
    this.isTyping = false;
    this.isStreaming = true;
    this.debate?.sending();
    this.chatInput.style.display = 'none';
    this.portrait.setInputVisible(false);
    const show = text => {
      if (this.usesPortrait(npc)) this.portrait.display(turn.message, text);
      else this.dialogueBox.show(text, true);
    };
    show(check ? '正在确认这句话有没有保存…' : '…');
    let stream = '';
    const waiting = setTimeout(() => {
      if (current() && !stream && !check) show('还在等回复。你可以先离开，回来后会核对这句话。');
    }, 5000);
    const sentAt = performance.now();
    let firstMs;
    let draft = turn.draft ?? turn.message;
    let unresolved = true;
    try {
      const result = await deliver(turn, chunk => {
        if (!current()) return;
        if (firstMs === undefined && chunk) {
          firstMs = Math.min(120000, Math.round(performance.now() - sentAt));
        }
        stream += chunk;
        show(stream);
      }, current, !!check);
      if (!current()) return;
      const kind = classify(result);
      if (this.debate) this.debate.failed = kind !== 'saved';
      unresolved = kind === 'unknown' || kind === 'pending';
      if (kind === 'saved') {
        this.debate?.record(turn, result);
        if (!turn.debate && turn.topic) this.onDailySaved?.(turn, result);
        this.topic = null;
        if (draft === turn.message) draft = '';
        markLocalProgress();
        track('reply', npc.id, result.recovered ? undefined : firstMs);
        show(result.response);
        if (result.recovered && this.book?.key) this.book.load();
        else this.book?.complete(result);
        if (this.usesPortrait(npc)) this.portrait.complete(turn.message, result);
      } else {
        if (!check) track('failure', npc.id);
        if (kind === 'fallback') {
          const label = result.reason === 'trial_budget' ? '今日试玩额度不足' : '临时提示';
          show('【' + label + '】' + result.notice);
        } else if (kind === 'unsaved') {
          const notice = '这句话没有保存。已保留草稿，你可以修改后再发送。';
          this.drafts.set(npc.id, { player: turn.player, original: turn.message, text: draft, notice, topic: turn.topic });
          show(notice);
        } else {
          show('暂时无法确认是否保存。你可以先修改草稿，点「再确认」只核对原话，不会重发。');
        }
      }
    } finally {
      clearTimeout(waiting);
      if (id === this.dialogueId) {
        if (!unresolved) this.pendingTurns.delete(npc.id);
        this.currentMessage = '';
        this.isStreaming = false;
        if (this.usesPortrait(npc)) this.enableInput(draft, unresolved);
      }
    }
  }

  enableInput(draft = '', checkOnly = false) {
    this.chatInput.value = draft;
    this.savePlayInput();
    if (this.debate) {
      this.debate.toggle.disabled = checkOnly;
      this.debate.render();
    }
    this.isTyping = true;
    this.chatInput.toggleAttribute('data-pending', checkOnly);
    this.portrait.sendBtn.textContent = checkOnly ? '再确认' : '发送';
    this.chatInput.style.display = 'block';
    this.portrait.setInputVisible(true);
    // 手机端不自动弹软键盘，避免遮挡开场对白与快捷选项
    if (!document.body.classList.contains('touch')) {
      this.chatInput.focus();
    }
  }

  // === UI Management ===
  
  updateDialogueText() {
    const displayText = this.currentMessage + (this.cursorVisible ? '|' : '');
    this.dialogueBox.show(displayText, true);
  }

  restartTypingPrompt() {
    const pending = this.pendingTurn();
    if (pending) {
      this.enableInput(pending.draft ?? pending.message, true);
      return;
    }
    this.currentMessage = '';
    this.isTyping = true;

    this.stopCursorBlink();
    this.dialogueBox.show('请输入内容，按回车发送', true);

    this.chatInput.value = '';
    this.chatInput.style.display = 'block';
    this.chatInput.focus();
  }

  // === Cursor Management ===
  
  startCursorBlink() {
    this.cursorBlinkEvent = this.scene.time.addEvent({
      delay: 300,  
      callback: () => {
        if (this.dialogueBox.isVisible() && this.isTyping) {
          this.cursorVisible = !this.cursorVisible;
          this.updateDialogueText();
        }
      },
      loop: true
    });
  }

  stopCursorBlink() {
    if (this.cursorBlinkEvent) {
      this.cursorBlinkEvent.remove();
      this.cursorBlinkEvent = null;
    }
  }

  // === Dialogue Flow Control ===

  usesPortrait(npc) {
    return npc?.id === 'socrates' || npc?.portrait === true;
  }

  async startDialogue(philosopher, topic = null) {
    this.dialogueId++;

    this.topic = null;
    this.activePhilosopher = philosopher;
    this.chatInput.removeAttribute('data-pending');
    this.portrait.sendBtn.textContent = '发送';
    if (this.usesPortrait(philosopher)) {
      this.scene.player?.body?.setVelocity(0);
      this.dialogueBox?.show('', true);
      this.isTyping = false;
      this.portrait.open(this.chatInput, philosopher.id);
      this.debate?.open(philosopher);
      this.restorePlayInput(philosopher);
      this.history.select(philosopher.id);
      this.book?.open(philosopher.id);
      const id = this.dialogueId;
      const pending = this.pendingTurn();
      if (pending) return this.handleWebSocketMessage(pending);
      const stored = this.drafts.get(philosopher.id);
      const draft = stored?.player === getPlayerId() ? stored : null;
      this.topic = draft ? draft.topic : topic;
      if (draft?.notice) {
        if (this.debate) this.debate.failed = true;
        this.portrait.display(draft.original, draft.notice);
        this.enableInput(draft.text);
        return;
      }
      // A local prompt is not a philosopher's reply. Do not insert an unrelated
      // fixed opening into history or allow inscription before the first answer.
      if (this.topic) {
        if (this.topic.challenge) {
          // No request is made until the player accepts or edits the claim and sends it.
          this.debate.setGame({ round: 0, previous: null });
          this.enableInput(draft?.text ?? this.topic.text);
          this.topic = null;
          return;
        }
        this.enableInput(draft?.text ?? this.topic.text);
        this.previewTopic();
        track('opened', philosopher.id);
        return;
      }
      try {
        const turn = await ApiService.openPortrait(philosopher.id);
        if (id !== this.dialogueId) return;
        markLocalProgress();
        track('opened', philosopher.id);
        showOpening(this.portrait, turn, message => this.submitMessage(message));
        this.enableInput(draft?.text ?? '');
      } catch (error) {
        if (id === this.dialogueId) this.portrait.display('', '暂时无法读取对话，请关闭后重试。');
      }
      return;
    }
    this.isTyping = true;
    this.currentMessage = '';
    markLocalProgress();

    this.stopCursorBlink();
    this.dialogueBox.show('请输入内容，按回车发送', true);

    this.chatInput.value = '';
    this.chatInput.style.display = 'block';
    this.chatInput.focus();
  }

  closeDialogue() {
    if (this.chatInput) {
      const npc = this.activePhilosopher;
      if (this.isTyping && this.usesPortrait(npc) && !this.pendingTurn()) {
        const text = this.chatInput.value;
        const previous = this.drafts.get(npc.id);
        const player = getPlayerId();
        // Closing an untouched suggestion should leave free chat unchanged.
        if (text && (this.topic?.text !== text || previous?.notice || this.debate?.active)) {
          this.drafts.set(npc.id, { ...(previous?.player === player ? previous : {}), player, text, topic: this.topic });
        } else this.drafts.delete(npc.id);
        if (this.debate && !this.drafts.has(npc.id)) writePlay('input/' + npc.id, null, this.debate.owner);
      }
      this.chatInput.style.display = 'none';
      this.chatInput.blur();
    }

    this.dialogueBox?.hide();
    this.topic = null;
    this.isTyping = false;
    this.currentMessage = '';
    this.isStreaming = false;
    
    this.stopCursorBlink();
    this.dialogueId++;
    this.book?.close();
    this.debate?.close();
    this.portrait.close();
    WebSocketApiService.disconnect();
    if (this.inlineHistory) this.history.hide();
    this.onClose?.();
  }

  isInDialogue() {
    return this.dialogueBox ? this.dialogueBox.isVisible() : !this.portrait.root.hidden;
  }

  continueDialogue() {
    if (!this.dialogueBox?.isVisible() || this.usesPortrait(this.activePhilosopher)) return;
    
    if (this.isStreaming) {
      this.skipStreaming();
    } else if (!this.isTyping) {
      this.isTyping = true;
      this.currentMessage = '';
      this.dialogueBox.show('', false);
      this.restartTypingPrompt();
    }
  }

  // === Text Streaming ===
  
  async streamText(text, speed = 30) {
    this.isStreaming = true;
    let displayedText = '';
    
    this.stopCursorBlink();
    
    for (let i = 0; i < text.length; i++) {
      displayedText += text[i];
      this.dialogueBox.show(displayedText, true);
      
      await new Promise(resolve => setTimeout(resolve, speed));
      
      if (!this.isStreaming) break;
    }
    
    if (this.isStreaming) {
      this.dialogueBox.show(text, true);
    }
    
    this.isStreaming = false;
    return true;
  }

  skipStreaming() {
    if (this.activePhilosopher?.defaultMessage) this.isStreaming = false;
  }
}

export default DialogueManager;
