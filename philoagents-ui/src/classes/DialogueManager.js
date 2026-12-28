import { Notebook } from './Notebook';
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
  }

  // === Initialization ===

  initialize(dialogueBox) {

    this.dialogueBox = dialogueBox;
    if(!this.hasSetupListeners)
    {
      if (this.scene.input?.keyboard) this.setupKeyboardListeners();
      this.createChineseInput();
      this.history = createHistoryPanel(this.scene, this.inlineHistory ? this.portrait.root : null);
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
      const message = input.value.trim();
      if (!message) return;
      await this.submitMessage(message);
    };

    this.portrait = new SocratesPortrait(() => this.closeDialogue(), offerInscription, this.onEmotion, sendCurrent);

    if (this.inlineHistory) this.book = new Notebook(this.portrait, input);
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

  async handleWebSocketMessage() {
    const id = this.dialogueId;
    const npc = this.activePhilosopher;
    const message = this.currentMessage;
    this.isStreaming = true;
    this.streamingText = '';
    const show = text => {
      if (id !== this.dialogueId) return;
      if (this.usesPortrait(npc)) this.portrait.display(message, text);
      else this.dialogueBox.show(text, true);
    };
    show('…');
    const sentAt = performance.now();
    let firstMs;
    try {
      let result;
      try {
        result = await WebSocketApiService.sendMessage(npc, message, chunk => {
          if (firstMs === undefined && chunk) {
            firstMs = Math.min(120000, Math.round(performance.now() - sentAt));
          }
          this.streamingText += chunk;
          show(this.streamingText);
        }, this.book?.key);
      } catch (error) {
        // Only retry before the request was sent. A lost final frame must not duplicate a turn.
        if (id !== this.dialogueId || error.sent) throw error;
        result = await ApiService.sendMessage(npc, message, this.book?.key);
      }
      if (id !== this.dialogueId) return;
      if (result.response?.trim()) track('reply', npc.id, firstMs);
      show(result.response);
      this.book?.complete(result);
      if (this.usesPortrait(npc)) this.portrait.complete(message, result);
    } catch (error) {
      if (id === this.dialogueId) {
        track('failure', npc.id);
        console.error(error);
        show('连接中断，请稍后重试。');
      }
    } finally {
      if (id === this.dialogueId) {
        this.currentMessage = '';
        this.isStreaming = false;
        if (this.usesPortrait(npc)) this.enableInput();
      }
    }
  }

  enableInput() {
    this.isTyping = true;
    this.chatInput.value = '';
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

  async startDialogue(philosopher) {
    this.dialogueId++;

    this.activePhilosopher = philosopher;
    if (this.usesPortrait(philosopher)) {
      this.scene.player?.body?.setVelocity(0);
      this.dialogueBox?.show('', true);
      this.isTyping = false;
      this.portrait.open(this.chatInput, philosopher.id);
      this.history.select(philosopher.id);
      this.book?.open(philosopher.id);
      const id = this.dialogueId;
      try {
        const turn = await ApiService.openPortrait(philosopher.id);
        if (id !== this.dialogueId) return;
        track('opened', philosopher.id);
        showOpening(this.portrait, turn, message => this.submitMessage(message));
        this.enableInput();
      } catch (error) {
        if (id === this.dialogueId) this.portrait.display('', '暂时无法读取对话，请关闭后重试。');
      }
      return;
    }
    this.isTyping = true;
    this.currentMessage = '';

    this.stopCursorBlink();
    this.dialogueBox.show('请输入内容，按回车发送', true);

    this.chatInput.value = '';
    this.chatInput.style.display = 'block';
    this.chatInput.focus();
  }

  closeDialogue() {
    if (this.chatInput) {
      this.chatInput.style.display = 'none';
      this.chatInput.blur();
    }

    this.dialogueBox?.hide();
    this.isTyping = false;
    this.currentMessage = '';
    this.isStreaming = false;
    
    this.stopCursorBlink();
    this.dialogueId++;
    this.book?.close();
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
