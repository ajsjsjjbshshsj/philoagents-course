import {
  bindContact,
  bindFormError,
  changePassword,
  changePasswordFormError,
  loginAccount,
  loginFormError,
  logoutAccount,
  normalizeContact,
  registerAccount,
  registerFormError,
  resetPassword,
  resetPasswordFormError,
  safeReturnPath,
  sendVerificationCode,
  syncLoggedInProgress,
} from './services/auth.js';

const $ = (id) => document.getElementById(id);
const statusEl = $('status');
const params = new URLSearchParams(location.search);
const returnPath = safeReturnPath(params.get('next') || '/3d.html');
$('back-link').href = `.${returnPath}`;

const countdowns = new Map();
let busy = false;

function setStatus(text, isError = false) {
  statusEl.textContent = text || '';
  statusEl.classList.toggle('error', Boolean(isError && text));
  if (text) statusEl.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
}

function setBusy(next) {
  busy = next;
  document.querySelectorAll('button').forEach((button) => {
    if (button.classList.contains('code-btn') && countdowns.has(button)) return;
    button.disabled = next;
  });
}

function formValues(form) {
  return Object.fromEntries(new FormData(form).entries());
}

function showView(name) {
  document.querySelectorAll('#guest-panel .tab').forEach((tab) => {
    tab.classList.toggle('active', tab.dataset.view === name);
  });
  $('login-form').hidden = name !== 'login';
  $('register-form').hidden = name !== 'register';
  $('reset-form').hidden = name !== 'reset';
}

function renderAccount(account) {
  $('guest-panel').hidden = true;
  $('account-panel').hidden = false;
  const email = account.email_masked || '未绑定';
  const phone = account.phone_masked || '未绑定';
  $('account-meta').textContent =
    `${account.display_name || '访客'}　邮箱：${email}　手机：${phone}`;
}

function renderGuest() {
  $('guest-panel').hidden = false;
  $('account-panel').hidden = true;
}

function startCountdown(button) {
  let left = 60;
  button.disabled = true;
  button.textContent = `${left} 秒后重发`;
  const timer = setInterval(() => {
    left -= 1;
    if (left <= 0) {
      clearInterval(timer);
      countdowns.delete(button);
      button.disabled = busy;
      button.textContent = '发送验证码';
      return;
    }
    button.textContent = `${left} 秒后重发`;
  }, 1000);
  countdowns.set(button, timer);
}

async function withSubmit(work) {
  if (busy) return;
  setBusy(true);
  try {
    await work();
  } catch (error) {
    setStatus(error.message || '操作失败，请稍后重试。', true);
  } finally {
    setBusy(false);
  }
}

document.querySelectorAll('#guest-panel .tab').forEach((tab) => {
  tab.addEventListener('click', () => {
    showView(tab.dataset.view);
    setStatus('');
  });
});

document.querySelectorAll('.code-btn').forEach((button) => {
  button.addEventListener('click', () => withSubmit(async () => {
    const form = button.closest('form');
    const contact = formValues(form).contact;
    const parsed = normalizeContact(contact);
    if (!parsed.ok) {
      setStatus(parsed.error, true);
      return;
    }
    setStatus('正在发送验证码…');
    await sendVerificationCode(parsed.contact, button.dataset.purpose);
    startCountdown(button);
    setStatus('若该联系方式可用，验证码已发出。请在 10 分钟内填写。');
  }));
});

$('login-form').addEventListener('submit', (event) => {
  event.preventDefault();
  withSubmit(async () => {
    const values = formValues(event.target);
    const problem = loginFormError(values);
    if (problem) {
      setStatus(problem, true);
      return;
    }
    const parsed = normalizeContact(values.contact);
    const result = await loginAccount({ contact: parsed.contact, password: values.password });
    const notice = result.progress?.notice || '已登录。';
    setStatus(notice);
    renderAccount(result.account);
  });
});

$('register-form').addEventListener('submit', (event) => {
  event.preventDefault();
  withSubmit(async () => {
    const values = formValues(event.target);
    const problem = registerFormError({
      contact: values.contact,
      password: values.password,
      confirm: values.confirm,
      code: values.code,
      displayName: values.display_name,
    });
    if (problem) {
      setStatus(problem, true);
      return;
    }
    const parsed = normalizeContact(values.contact);
    const result = await registerAccount({
      contact: parsed.contact,
      password: values.password,
      code: values.code,
      display_name: values.display_name,
    });
    setStatus(result.progress?.notice || '注册成功，已登录。');
    renderAccount(result.account);
  });
});

$('reset-form').addEventListener('submit', (event) => {
  event.preventDefault();
  withSubmit(async () => {
    const values = formValues(event.target);
    const problem = resetPasswordFormError(values);
    if (problem) {
      setStatus(problem, true);
      return;
    }
    const parsed = normalizeContact(values.contact);
    const result = await resetPassword({
      contact: parsed.contact,
      code: values.code,
      new_password: values.password,
      confirm_password: values.confirm,
    });
    showView('login');
    setStatus(result.detail || '密码已重置，请使用新密码登录。');
  });
});

$('change-form').addEventListener('submit', (event) => {
  event.preventDefault();
  withSubmit(async () => {
    const values = formValues(event.target);
    const problem = changePasswordFormError({
      current: values.current_password,
      password: values.new_password,
      confirm: values.confirm_password,
    });
    if (problem) {
      setStatus(problem, true);
      return;
    }
    const result = await changePassword(values);
    event.target.reset();
    setStatus(result.detail || '密码已更新。');
  });
});

async function submitBind(event, channel) {
  event.preventDefault();
  await withSubmit(async () => {
    const values = formValues(event.target);
    const problem = bindFormError({ ...values, channel });
    if (problem) {
      setStatus(problem, true);
      return;
    }
    const parsed = normalizeContact(values.contact);
    const result = await bindContact({
      contact: parsed.contact,
      code: values.code,
      password: values.password,
    });
    event.target.reset();
    renderAccount(result.account);
    setStatus(channel === 'email' ? '邮箱已更新。' : '手机号已更新。');
  });
}

$('bind-email-form').addEventListener('submit', (event) => submitBind(event, 'email'));
$('bind-phone-form').addEventListener('submit', (event) => submitBind(event, 'phone'));

$('logout-btn').addEventListener('click', () => withSubmit(async () => {
  await logoutAccount();
  renderGuest();
  showView('login');
  setStatus('已退出登录。游客仍可继续漫游。');
}));

syncLoggedInProgress()
  .then((me) => {
    if (me?.account) {
      renderAccount(me.account);
      if (me.account.progress_bound) setStatus('已登录，进度已与账号同步。');
    } else {
      renderGuest();
    }
  })
  .catch(() => {
    renderGuest();
  });
