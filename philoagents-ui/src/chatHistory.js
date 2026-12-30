
import ApiService from './services/ApiService';
import { offerInscription } from './classes/InscriptionCard';
import { debateLabel } from './classes/Debate.js';

function appendSources(details, sources) {
    const seen = new Set();
    for (const source of sources) {
        const key = JSON.stringify([source.reference, source.url, source.summary]);
        if (seen.has(key)) continue;
        seen.add(key);
        const line = document.createElement('p');
        const link = typeof source.url === 'string' && /^https:\/\/[a-z0-9.-]+\//i.test(source.url);
        const title = document.createElement(link ? 'a' : 'span');
        if (link) {
            title.href = source.url;
            title.target = '_blank';
            title.rel = 'noopener noreferrer';
        }
        title.textContent = source.reference;
        line.append(title);
        if (source.summary) {
            const guide = document.createElement('span');
            guide.className = 'reading-guide';
            guide.textContent = '编者导读 · ' + source.summary;
            line.append(guide);
        }
        details.append(line);
    }
}

export function createHistoryPanel(scene, portrait = null) {
    // 聊天记录按钮
    const button = document.createElement('button');
    button.textContent = '📜 聊天记录';

    Object.assign(button.style, {
        position: 'fixed',
        right: '20px',
        top: '20px',
        zIndex: '9998',
        padding: '10px 16px',
        background: '#254b73',
        color: 'white',
        border: 'none',
        borderRadius: '8px',
        cursor: 'pointer'
    });

    // 历史记录窗口
    const panel = document.createElement('div');

    Object.assign(panel.style, {
        position: 'fixed',
        right: '20px',
        top: '70px',
        width: 'min(440px, 90vw)',
        height: 'min(550px, 70vh)',
        zIndex: '9999',
        display: 'none',
        flexDirection: 'column',
        gap: '10px',
        padding: '16px',
        boxSizing: 'border-box',
        background: '#192536',
        color: 'white',
        borderRadius: '12px',
        fontFamily: 'Microsoft YaHei, Arial, sans-serif'
    });

    const title = document.createElement('h3');
    title.textContent = '聊天历史记录';
    title.style.margin = '0';

    const close = document.createElement('button');
    close.textContent = '关闭';

    const picker = document.createElement('select');
    picker.style.padding = '10px';

    // 从当前游戏中的 NPC 列表创建选项（带 defaultMessage 的 NPC 不能聊天，后端也不认识它们）
    for (const npc of scene.philosophers) {
        if (npc.defaultMessage) {
            continue;
        }

        const option = document.createElement('option');
        option.value = npc.id;
        option.textContent = npc.displayName;
        picker.appendChild(option);
    }

    const messages = document.createElement('div');

    Object.assign(messages.style, {
        flex: '1',
        minHeight: '0',
        overflowY: 'auto',
        display: 'flex',
        flexDirection: 'column',
        gap: '10px'
    });

    const header = document.createElement('div');
    header.className = 'history-head';
    header.append(title, close);
    panel.append(header, picker, messages);
    if (portrait) {
        button.removeAttribute('style');
        button.className = 'history-toggle';
        button.textContent = '历史对白';
        panel.removeAttribute('style');
        panel.style.display = 'none';
        panel.className = 'history-panel';
        close.textContent = '×';
        close.setAttribute('aria-label', '关闭历史记录');
        picker.removeAttribute('style');
        messages.removeAttribute('style');
        messages.className = 'history-messages';
        portrait.querySelector('header').insertBefore(button, portrait.querySelector('header button'));
        portrait.querySelector('.socrates-entry').before(panel);
    } else {
        document.body.append(button, panel);
    }

    function addBubble(speaker, text, isPlayer, turn) {
        const shareable = !!portrait || picker.value === 'socrates';
        const philosopher_id = picker.value;
        const bubble = document.createElement(shareable ? 'button' : 'div');
        if (shareable) {
            bubble.className = 'history-line';
            bubble.title = '点击对白刻入石板';
            bubble.onclick = () => offerInscription({ ...turn, philosopher_id });
        }

        bubble.textContent = `${speaker}\n${text}`;

        Object.assign(bubble.style, {
            padding: '12px',
            borderRadius: '10px',
            background: isPlayer ? '#315c86' : '#344154',
            whiteSpace: 'pre-wrap',
            overflowWrap: 'anywhere',
            lineHeight: '1.6'
        });

        messages.appendChild(bubble);
    }

    // 从 MongoDB 读取，而不是 localStorage
    let loading;
    async function loadHistory() {
        loading?.abort();
        const request = loading = new AbortController();
        const timeout = setTimeout(() => request.abort(), 10000);
        messages.textContent = '正在读取聊天记录...';

        try {
            const requested = picker.value;
            const turns = await ApiService.getChatHistory(requested, request.signal);
            if (loading !== request || picker.value !== requested) return;

            messages.replaceChildren();

            if (turns.length === 0) {
                messages.textContent = '暂无聊天记录';
                return;
            }

            const npcName =
                picker.options[picker.selectedIndex]?.textContent
                || picker.value;

            for (const turn of turns) {
                if (portrait && turn.debate) {
                    const evidence = Object.values(turn.debate.evidence || {});
                    const stage = document.createElement(evidence.length ? 'details' : 'small');
                    stage.className = 'history-debate';
                    const title = `柱廊交锋　${turn.debate.round} / 4　·　${debateLabel(turn.debate)}`;
                    if (evidence.length) {
                        const heading = document.createElement('summary');
                        heading.textContent = title;
                        stage.append(heading);
                        for (const text of evidence) {
                            const quote = document.createElement('p');
                            quote.textContent = '「' + text + '」';
                            stage.append(quote);
                        }
                    } else stage.textContent = title;
                    messages.append(stage);
                }
                if (turn.user_message) addBubble('我', turn.user_message, true, turn);
                addBubble(npcName, turn.assistant_message, false, turn);
                if (portrait && turn.sources?.length) {
                    const details = document.createElement('details');
                    details.className = 'history-sources';
                    const summary = document.createElement('summary');
                    summary.textContent = '本轮检索资料';
                    details.append(summary);
                    appendSources(details, turn.sources);
                    const note = document.createElement('small');
                    note.textContent = '这些资料供模型参考，回答由 AI 生成，可能与原文有出入。';
                    details.append(note);
                    messages.append(details);
                }
            }

            messages.scrollTop = messages.scrollHeight;

        } catch {
            if (loading === request) messages.textContent = '暂时读不到历史对白，请稍后重试。';
        } finally {
            clearTimeout(timeout);
            if (loading === request) loading = null;
        }
    }

    const isOpen = () => panel.style.display !== 'none';
    const hide = () => {
        loading?.abort();
        loading = null;
        messages.replaceChildren();
        panel.style.display = 'none';
        portrait?.classList.remove('history-open');
        button.setAttribute('aria-expanded', 'false');
    };
    button.addEventListener('click', () => {
        if (isOpen()) return hide();
        portrait?.classList.add('history-open');
        panel.style.display = 'flex';
        button.setAttribute('aria-expanded', 'true');
        loadHistory();
    });

    picker.addEventListener('change', loadHistory);
    close.addEventListener('click', hide);

    // 防止 HTML 面板中的按键影响人物移动
    panel.addEventListener('keydown', event => {
        event.stopPropagation();
        if (event.key === 'Escape') hide();
    });

    // 离开游戏场景时清理 HTML 元素
    scene.events?.once('shutdown', () => {
        hide();
        button.remove();
        panel.remove();
    });
    return { hide, isOpen, select(id) { if (portrait) picker.value = id; } };
}
