import {
  OVERWRITE_NOTICE,
  PRIVACY_NOTICE,
  applyRestoredIdentity,
  formatRecoveryCode,
  issueRecoveryCode,
  markLocalProgress,
  recoveryButtons,
  recoveryInputError,
  recoveryStatus,
  restoreRecoveryCode,
  revokeRecoveryCode,
  shouldConfirmOverwrite,
} from '../services/recovery.js';

export function mountRecoveryPanel() {
  const dialog = document.createElement('dialog');
  dialog.id = 'recovery';
  dialog.setAttribute('aria-labelledby', 'recovery-title');
  dialog.innerHTML = `
    <header>
      <h2 id="recovery-title">跨设备找回</h2>
      <button type="button" id="recovery-close" aria-label="关闭找回">×</button>
    </header>
    <p class="recovery-privacy">${PRIVACY_NOTICE}</p>
    <p class="recovery-lead">完全可选。不生成恢复码也可以继续漫游和对话。</p>
    <section>
      <h3>本机恢复码</h3>
      <p class="recovery-status" role="status">尚未查看。</p>
      <p class="recovery-code" hidden></p>
      <div class="recovery-actions">
        <button type="button" data-act="issue">生成恢复码</button>
        <button type="button" data-act="copy" hidden>复制</button>
        <button type="button" data-act="rotate" hidden>重新生成</button>
        <button type="button" data-act="revoke" hidden>作废旧码</button>
      </div>
    </section>
    <section>
      <h3>在此设备恢复进度</h3>
      <label>输入恢复码
        <input id="recovery-input" type="text" autocomplete="off" spellcheck="false" maxlength="48" placeholder="XXXX-XXXX-XXXX-XXXX-XXXX-XXXX-XXXX-XXXX" />
      </label>
      <div class="recovery-actions">
        <button type="button" data-act="restore">恢复进度</button>
      </div>
    </section>
    <p class="recovery-message" role="status"></p>`;
  document.body.append(dialog);

  const status = dialog.querySelector('.recovery-status');
  const codeBox = dialog.querySelector('.recovery-code');
  const message = dialog.querySelector('.recovery-message');
  const input = dialog.querySelector('#recovery-input');
  const issueBtn = dialog.querySelector('[data-act=issue]');
  const copyBtn = dialog.querySelector('[data-act=copy]');
  const rotateBtn = dialog.querySelector('[data-act=rotate]');
  const revokeBtn = dialog.querySelector('[data-act=revoke]');
  let currentCode = '';
  let hasCode = false;

  const setMessage = (text) => {
    message.textContent = text || '';
  };

  const syncButtons = () => {
    const visible = recoveryButtons({ hasCode, showingCode: Boolean(currentCode) });
    issueBtn.hidden = !visible.issue;
    copyBtn.hidden = !visible.copy;
    rotateBtn.hidden = !visible.rotate;
    revokeBtn.hidden = !visible.revoke;
  };

  const showCode = (code) => {
    currentCode = formatRecoveryCode(code) || code;
    codeBox.hidden = !currentCode;
    codeBox.textContent = currentCode;
    if (currentCode) hasCode = true;
    syncButtons();
  };

  async function refreshStatus() {
    status.textContent = '正在查看…';
    try {
      const data = await recoveryStatus();
      hasCode = Boolean(data.has_code);
      if (hasCode) markLocalProgress();
      status.textContent = hasCode
        ? '已保存恢复码。完整码只在生成或重新生成时显示一次。'
        : '尚未生成恢复码。';
      if (!hasCode) showCode('');
      else syncButtons();
    } catch (error) {
      status.textContent = error.message || '暂时无法查看恢复码状态。';
    }
  }

  async function issue(confirmRotate) {
    if (confirmRotate && !confirm('重新生成会立即作废旧恢复码。确定继续？')) return;
    setMessage('正在生成…');
    try {
      const data = await issueRecoveryCode();
      showCode(data.code);
      status.textContent = '请立即复制并妥善保存。关闭后无法再次查看完整恢复码。';
      setMessage('已生成。旧码如存在，现已作废。');
    } catch (error) {
      setMessage(error.message || '生成失败，请稍后重试。');
    }
  }

  dialog.querySelector('#recovery-close').onclick = () => dialog.close();
  issueBtn.onclick = () => issue(false);
  rotateBtn.onclick = () => issue(true);
  copyBtn.onclick = async () => {
    if (!currentCode) return;
    try {
      await navigator.clipboard.writeText(currentCode);
      setMessage('已复制到剪贴板。');
    } catch {
      setMessage('无法自动复制，请手动选中恢复码。');
    }
  };
  revokeBtn.onclick = async () => {
    if (!confirm('作废后，旧恢复码立即失效。确定继续？')) return;
    try {
      await revokeRecoveryCode();
      hasCode = false;
      showCode('');
      status.textContent = '恢复码已作废。';
      setMessage('');
    } catch (error) {
      setMessage(error.message || '作废失败，请稍后重试。');
    }
  };
  dialog.querySelector('[data-act=restore]').onclick = async () => {
    const problem = recoveryInputError(input.value);
    if (problem) {
      setMessage(problem);
      return;
    }
    if (shouldConfirmOverwrite() && !confirm(OVERWRITE_NOTICE)) return;
    setMessage('正在恢复…');
    try {
      const data = await restoreRecoveryCode(input.value.trim());
      applyRestoredIdentity(data);
      setMessage('已恢复，正在重新载入…');
      location.reload();
    } catch (error) {
      setMessage(
        error.status === 429
          ? '尝试次数过多，请稍后再试。'
          : error.message || '恢复码无效或已作废',
      );
    }
  };

  const open = () => {
    setMessage('');
    input.value = '';
    dialog.showModal();
    refreshStatus();
  };

  syncButtons();

  return {
    dialog,
    open,
    get isOpen() {
      return dialog.open;
    },
  };
}
