/* 账户管理页：概览 / API Key 管理 / 使用统计 / 果真MCP */

const $ = selector => document.querySelector(selector);
const $$ = selector => Array.from(document.querySelectorAll(selector));

const esc = value => String(value ?? '').replace(/[&<>"']/g, ch => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
}[ch]));

const number = value => Number(value || 0).toLocaleString('zh-CN');
const day = value => (value ? String(value).slice(0, 10) : '—');

const state = {
  account: null,
  usage: null,
  days: 30,
  capsKey: null,
  authMode: 'login',
  authProviders: [],
  emailLogin: false,
  email: '',
};

// ── 中英切换 ────────────────────────────────────────────────────────────
let language = localStorage.getItem('guozhen-language') === 'en' ? 'en' : 'zh';
const ACCOUNT_EN = {
  '果真Server': 'GuozhenServer', '© 2026 果真Server': '© 2026 GuozhenServer',
  '果真Server logo': 'GuozhenServer logo', '果真首页': 'GuozhenServer home', '主导航': 'Main navigation',
  '发现课程': 'Discover courses', '字幕搜索': 'Caption search', '课程平台': 'Platforms',
  '关于': 'About', '返回首页': 'Back to home', '退出登录': 'Sign out',
  '服务条款': 'Terms', '隐私政策': 'Privacy',
  '真实公开课数据开放平台 · 课程内容及播放由原平台提供 ·':
    'Open course data platform · course content and playback are provided by the original platforms ·',
  '登录账户': 'Sign in',
  '登录后可管理账户、评分与接入申请。':
    'Sign in to manage your account, ratings, and access requests.',
  '正在加载登录方式…': 'Loading sign-in options…',
  '用 GitHub 登录': 'Continue with GitHub',
  '用 Google 登录': 'Continue with Google',
  '或使用邮箱验证码': 'or use an email code',
  '发送验证码': 'Send code',
  '重新发送': 'Resend code',
  '6 位验证码': '6-digit code',
  '验证码已发送，10 分钟内有效': 'Code sent. Valid for 10 minutes.',
  '验证码已重新发送': 'Code sent again.',
  '请输入 6 位数字验证码': 'Enter the 6-digit code.',
  '请填写邮箱': 'Enter your email address.',
  '登录成功': 'Signed in.',
  '登录已过期，请重新点击登录按钮。': 'Sign-in expired. Please try again.',
  '第三方登录失败，请稍后重试。': 'Sign-in failed. Please try again later.',
  '登录失败，请重试。': 'Sign-in failed. Please retry.',
  '登录后管理 API Key、查看使用统计与开通果真MCP。':
    'Sign in to manage API keys, view usage, and enable Guozhen MCP.',
  '登录': 'Sign in', '注册': 'Register', '昵称': 'Display name',
  '邮箱': 'Email', '密码（至少 8 位）': 'Password (at least 8 characters)',
  '概览': 'Overview', 'API Key 管理': 'API keys', '使用统计': 'Usage',
  '果真MCP': 'Guozhen MCP', '申请审核': 'Applications',
  '账户信息、本月用量与 MCP 接入状态一览。':
    'Account info, monthly usage, and MCP status at a glance.',
  '本月调用': 'Calls this month', '有效 API Key': 'Active API keys', '最多 10 个': 'Up to 10',
  '已开通 MCP 能力': 'MCP tools enabled', '按 Key 独立开通': 'Enabled per key',
  '近 7 天调用': 'Calls in last 7 days', 'API + MCP 工具调用': 'API + MCP tool calls',
  '账户信息': 'Account', '登录邮箱': 'Email', '注册时间': 'Joined',
  '额度重置': 'Quota resets', '月度额度': 'Monthly quota', '快速开始': 'Quick start',
  '在「API Key 管理」创建一个 Key，并立即复制保存。':
    'Create a key in “API keys” and copy it right away.',
  '在该 Key 的「MCP 开通状态」里至少开通一个能力。':
    'Enable at least one MCP tool for that key.',
  '到「果真MCP」复制客户端配置，粘贴到你的 Agent 客户端。':
    'Copy the client config from “Guozhen MCP” into your agent.',
  'MCP 权限与 REST API 权限互相独立：开通 MCP 不影响 API 调用。':
    'MCP permissions are independent from REST API access.',
  'Key 用于 REST API 与果真MCP；MCP 能力需单独开通。QPS 为该 Key 每个接口的每秒上限，本月调用额度按账户共享。':
    'Keys work for both the REST API and Guozhen MCP; MCP tools are enabled per key. QPS is the per-endpoint limit for each key; monthly quota is shared by the account.',
  '创建 API Key': 'Create API key',
  '请立即复制，关闭后无法再次查看完整 Key。':
    'Copy it now — the full key cannot be shown again.',
  '复制': 'Copy', '名称': 'Name', '前缀': 'Prefix', 'QPS': 'QPS',
  'MCP 开通状态': 'MCP tools', '创建时间': 'Created', '操作': 'Actions',
  '还没有 API Key，点击右上角「创建 API Key」开始。':
    'No API keys yet. Use “Create API key” in the top right.',
  '按调用类型与能力统计；时间按 UTC 自然日聚合。':
    'Breakdown by call type and tool; days are UTC.',
  '近 7 天': 'Last 7 days', '近 30 天': 'Last 30 days',
  'API 调用': 'API calls', 'REST 接口': 'REST endpoints', 'MCP 调用': 'MCP calls',
  '工具调用次数': 'Tool invocations', '协议请求': 'Protocol requests',
  '不计入能力用量': 'Not counted as tool usage', '合计': 'Total',
  '含协议请求': 'Includes protocol requests', '按能力': 'By capability', '类型': 'Type',
  '能力 / 接口': 'Capability / endpoint', '调用次数': 'Calls',
  '所选时间范围内还没有调用记录。': 'No calls in the selected range.',
  '按天': 'Daily', '深色为 MCP 调用，浅灰为 API 调用':
    'Dark bars are MCP calls; light bars are API calls',
  '建立会话、获取工具列表等协议请求不调用底层能力，不计入能力用量。':
    'Session setup and tool listing do not invoke tools and do not count toward usage.',
  '以 MCP Server（Streamable HTTP）形式开放公开课能力，大模型与 Agent 可直接把能力当作工具调用。':
    'Open course capabilities as an MCP server (Streamable HTTP) so models and agents can call them as tools.',
  'MCP 服务地址': 'MCP endpoint', '传输协议': 'Transport',
  '建议超时': 'Recommended timeout', '鉴权': 'Auth', '请求头': 'Header',
  '，与其他能力共用同一个 Key': ' (same key as other capabilities)',
  '工具发现': 'Tool discovery',
  '客户端连接后自动获取（': 'Discovered automatically after connecting (',
  '）': ')',
  '可用工具由客户端连接后自动获取，无需手动配置；只会返回该 Key 已开通的能力。':
    'Tools are discovered automatically after connecting; only tools enabled for the key are returned.',
  '可用工具（8 个）': 'Available tools (8)',
  '在「API Key 管理」的「MCP 开通状态」列中，为所用 Key 开通需要的能力（至少一个）；MCP 权限与 API 权限互相独立。':
    'In “API keys”, enable the tools you need for the key (at least one). MCP permissions are independent from API access.',
  '复制下方「客户端配置」，粘贴到客户端的 MCP 设置中（或手动添加远程 MCP Server：地址填上方服务地址，请求头加':
    'Copy the client config below into your MCP client (or add a remote MCP server manually: use the endpoint above and header',
  '）。': ' ).',
  '客户端连接成功后会自动列出工具，对话中由模型按需调用。':
    'After connecting, the client lists tools automatically and the model calls them as needed.',
  '客户端配置': 'Client config', '调用计数': 'Usage counting',
  '每次调用工具时，平台会以同一个 Key 执行对应的底层能力，计 1 次，在「使用统计」中记为该能力的「MCP 调用」。':
    'Each tool call runs the underlying capability with the same key and counts as one “MCP call” for that tool in Usage.',
  '8 个能力工具调用次数之和，就是果真MCP 的总用量。':
    'The sum of all tool calls is the total Guozhen MCP usage.',
  '建立会话、获取工具列表等协议请求不调用底层能力，不计入能力用量，在「使用统计」底部单独提示次数。':
    'Session setup and tool listing do not invoke tools; they are reported separately in Usage.',
  '建议复用会话：建立一次会话后连续调用工具，可减少协议请求。':
    'Reuse a session: keep calling tools within one session to reduce protocol requests.',
  '限流': 'Rate limits',
  'QPS：按 Key 在每个接口/工具上分别限制，各 Key 的上限见「API Key 管理」中的 QPS 列。':
    'QPS is limited per key and per endpoint/tool; see the QPS column in API keys.',
  '超出后返回 HTTP 429，等待 1 秒后重试。':
    'Exceeding the limit returns HTTP 429; retry after one second.',
  '建议复用会话：建立一次会话后连续调用工具，不要每次调用都重新 initialize，可显著减少请求次数和触发限流的概率。':
    'Reuse a session instead of re-initializing on every call to avoid extra requests and rate limits.',
  '常见错误': 'Common errors', '返回': 'Response', '原因': 'Cause',
  '缺少': 'Missing', '或 Key 无效/已撤销': 'or the key is invalid/revoked',
  'Key 没有开通任何 MCP 能力，或调用的工具未开通 / Key 已停用':
    'The key has no MCP tools enabled, the tool is disabled, or the key is suspended',
  '超过 QPS 上限，或该 Key 本月调用额度已用完':
    'QPS limit exceeded, or the monthly quota is used up',
  '工具返回执行失败': 'Tool execution failed',
  '工具参数不符合要求，可在对话中补充更明确的条件后重试':
    'Invalid tool arguments; add clearer conditions and retry',
  '查看「申请接入」提交记录并通过 / 驳回。配置了 SMTP 时会同步发邮件通知申请人。':
    'Review access requests and approve or reject them. Applicants are emailed when SMTP is configured.',
  '查看「申请接入」提交记录并通过 / 驳回。配置了邮件服务时会同步发通知邮件给申请人。':
    'Review access requests and approve or reject them. Applicants are emailed when mail service is configured.',
  '刷新': 'Refresh', '待审核': 'Pending', '已通过': 'Approved', '已驳回': 'Rejected',
  '编号': 'ID', '申请人': 'Applicant', '类型 / 套餐': 'Type / plan', '用途': 'Purpose',
  '状态': 'Status', '提交时间': 'Submitted', '暂无申请记录。': 'No applications yet.',
  '给这个 Key 起个名字，方便区分用途（如「生产环境」「本地调试」）。':
    'Name this key so you can tell it apart (e.g. production, local).',
  '取消': 'Cancel', '创建': 'Create', '开通 MCP 能力': 'Enable MCP tools',
  'Key：': 'Key: ',
  '。MCP 权限与 API 权限互相独立，未开通任何能力时 MCP 请求返回 403。':
    '. MCP permissions are independent from API access; MCP requests return 403 when no tool is enabled.',
  '全选': 'Select all', '清空': 'Clear', '保存': 'Save',
  '未开通': 'Not active', '已开通': 'Active', '管理': 'Manage', '开通': 'Enable',
  '通过': 'Approve', '驳回': 'Reject', '已更新': 'Updated',
  '撤销': 'Revoke', '次': 'calls', '项': 'tools', '次/月': 'calls/month',
  '所有 Key 共享': 'Shared by all keys', '额度重置：': 'Resets on ',
  '所有 API Key 共享': 'shared by all API keys',
  '默认 API Key': 'Default API key', 'Key 已创建，请立即复制': 'Key created — copy it now',
  '已复制到剪贴板': 'Copied to clipboard', '复制失败，请手动选择': 'Copy failed, please select manually',
  '已退出登录': 'Signed out', '请填写昵称': 'Enter a display name',
  '网络错误，请稍后重试': 'Network error. Please try again.',
  '撤销后该 Key 将立即失效（含 MCP），确定继续？':
    'This key stops working immediately (including MCP). Continue?',
  '确认通过该申请？': 'Approve this application?',
  '确认驳回该申请？': 'Reject this application?',
  '已更新，并已发送邮件通知': 'Updated, notification email sent',
  '已更新（未发送邮件）': 'Updated (email not sent)',
  '个人免费版': 'Personal Free', '企业免费版': 'Enterprise Free',
  '企业专业版': 'Enterprise Pro', '企业旗舰版': 'Enterprise Scale',
  '个人': 'Personal', '企业': 'Enterprise', '套餐': 'Plan',
  'REST API': 'REST API', '近': 'Last', '天': 'days',
};

function t(zh, en) {
  return language === 'en' ? (en || ACCOUNT_EN[zh] || zh) : zh;
}

const TOOL_EN = {
  search_courses: 'Search free public courses by keyword; returns title, platform, teacher, subject and link.',
  search_subtitles: 'Full-text search inside video captions; returns matching segments, timestamps and course links.',
  get_course: 'Get one course by id, including caption segment counts.',
  get_taxonomy: 'List the subject taxonomy for filtering courses.',
  get_coverage: 'Count courses, searchable courses and rated courses by subject.',
  list_platforms: 'List source platforms with course and caption counts.',
  recommend_courses: 'Recommend courses for a learning goal and match the subject taxonomy.',
  ask_course_agent: 'Ask the AI course assistant about open courses; answers cite the site catalog.',
};

const originalNodes = new WeakMap();
const originalAttrs = new WeakMap();

function applyI18n(root = document) {
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const node = walker.currentNode;
    if (node.parentElement && node.parentElement.closest('script,style')) continue;
    if (!originalNodes.has(node)) originalNodes.set(node, node.nodeValue);
    const original = originalNodes.get(node);
    const trimmed = original.trim();
    if (!trimmed) continue;
    const translated = language === 'en' ? (ACCOUNT_EN[trimmed] || trimmed) : trimmed;
    node.nodeValue = original.replace(trimmed, translated);
  }
  root.querySelectorAll('[placeholder],[title],[aria-label],[alt]').forEach(el => {
    if (!originalAttrs.has(el)) originalAttrs.set(el, {});
    const cache = originalAttrs.get(el);
    for (const attr of ['placeholder', 'title', 'aria-label', 'alt']) {
      if (!el.hasAttribute(attr)) continue;
      cache[attr] ??= el.getAttribute(attr);
      const original = cache[attr];
      el.setAttribute(attr, language === 'en' ? (ACCOUNT_EN[original] || original) : original);
    }
  });
  document.documentElement.lang = language === 'en' ? 'en' : 'zh-CN';
  document.title = language === 'en' ? 'Account · GuozhenServer' : '账户管理 · 果真Server';
  const langButton = $('#langBtn');
  if (langButton) langButton.textContent = language === 'en' ? '中文' : 'EN';
}

function setLanguage(next) {
  language = next;
  localStorage.setItem('guozhen-language', language);
  applyI18n();
  if (state.account) {
    renderOverview();
    renderKeys();
    renderMcp();
    if (!$('.acct-pane[data-pane="usage"]').hidden && state.usage) renderUsage(state.usage);
    if (!$('.acct-pane[data-pane="admin"]').hidden) loadAdmin();
    if (!$('#capsModal').hidden && state.capsKey) openCapsModal(state.capsKey);
  } else {
    showGate();
  }
}


function toast(message) {
  const el = $('#toast');
  el.textContent = message;
  applyI18n(el);
  el.classList.add('show');
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => el.classList.remove('show'), 2400);
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    headers: {'Content-Type': 'application/json'},
    ...options,
  });
  let data = {};
  try { data = await response.json(); } catch (_) { /* 空响应（如 202） */ }
  if (!response.ok) throw new Error(data.error || `请求失败（HTTP ${response.status}）`);
  return data;
}

async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch (_) {
    const area = document.createElement('textarea');
    area.value = text;
    area.style.position = 'fixed';
    area.style.opacity = '0';
    document.body.appendChild(area);
    area.select();
    const ok = document.execCommand('copy');
    area.remove();
    return ok;
  }
}

// ── 登录 / 登出 ─────────────────────────────────────────────────────────
// 登录走 OAuth（/api/auth/<provider>/start），前端不再提交密码。

function showAuthError() {
  const code = new URLSearchParams(location.search).get('error');
  if (!code) return;
  const messages = {
    state: '登录已过期，请重新点击登录按钮。',
    oauth: '第三方登录失败，请稍后重试。',
  };
  const el = $('#authError');
  el.textContent = messages[code] || '登录失败，请重试。';
  el.hidden = false;
  const url = new URL(location.href);
  url.searchParams.delete('error');
  history.replaceState(null, '', url.pathname);
}

$('#topLogout').addEventListener('click', async () => {
  try { await api('/api/auth/logout', {method: 'POST', body: '{}'}); } catch (_) { /* 忽略 */ }
  state.account = null;
  showGate();
  toast(t('已退出登录'));
});

function showGate() {
  $('#authGate').hidden = false;
  $('#acctSide').hidden = true;
  $('#acctMain').hidden = true;
  $('#topUser').hidden = true;
  $('#topLogout').hidden = true;
  $('#adminNav').hidden = true;
  applyI18n();
}

function showApp(account) {
  state.account = account;
  $('#authGate').hidden = true;
  $('#acctSide').hidden = false;
  $('#acctMain').hidden = false;
  $('#topUser').hidden = false;
  $('#topLogout').hidden = false;
  $('#adminNav').hidden = !account.user.is_admin;
  $('#topEmail').textContent = account.user.email;
  $('#topAvatar').textContent = (account.user.display_name || 'G').trim().charAt(0).toUpperCase();
  applyCapabilities(account);
  renderOverview();
  renderKeys();
  renderMcp();
  applyI18n();
}

function hasCapability(name) {
  const caps = state.account && state.account.capabilities;
  return !Array.isArray(caps) || caps.includes(name);
}

/**
 * 边缘版只提供 profile / rating / apply / api_keys / usage，MCP、审核还没迁移。
 * 没有 capabilities 字段时（本地源站）按全部可用处理，保持原行为。
 */
function applyCapabilities(account) {
  if (!Array.isArray(account.capabilities)) return;
  const available = new Set(account.capabilities);
  const panes = {
    keys: available.has('api_keys'),
    usage: available.has('usage'),
    mcp: available.has('mcp'),
    admin: available.has('admin') && Boolean(account.user.is_admin),
  };
  $$('.side-btn[data-pane]').forEach(button => {
    const pane = button.dataset.pane;
    if (pane === 'overview') return;
    button.hidden = pane === 'admin' ? !panes.admin : !panes[pane];
  });
  $$('.acct-pane[data-pane]').forEach(pane => {
    if (pane.dataset.pane !== 'overview' && panes[pane.dataset.pane] === false) pane.hidden = true;
  });
  // MCP 尚未迁移时，隐藏与 MCP 相关的列、概览卡片和快速开始步骤，避免出现空弹窗。
  const mcpParts = ['#keyMcpHead', '#ovCapsCard', '#stepMcp', '#stepMcpClient', '#stepMcpHint'];
  mcpParts.forEach(selector => {
    const node = $(selector);
    if (node) node.hidden = !panes.mcp;
  });
  const intro = $('#keysIntro');
  if (intro) {
    intro.textContent = panes.mcp
      ? 'Key 用于 REST API 与果真MCP；MCP 能力需单独开通。QPS 为该 Key 每个接口的每秒上限，本月调用额度按账户共享。'
      : 'Key 用于调用 REST API。QPS 为该 Key 每个接口的每秒上限，本月调用额度按账户共享。';
  }
  const active = $('.side-btn[data-pane].active');
  if (active && active.hidden) {
    $$('.side-btn[data-pane]').forEach(item => item.classList.toggle('active', item.dataset.pane === 'overview'));
    $$('.acct-pane').forEach(pane => { pane.hidden = pane.dataset.pane !== 'overview'; });
  }
}

// ── 登录方式：先探测再渲染，避免先闪出邮箱表单 ────────────────────────────
// Worker 提供 /api/auth/providers；源站没有该接口（404），继续用邮箱密码登录。
// 不用 /api/health：它要统计 150 万行字幕，慢到会让登录卡片空白几秒。

async function setupAuthOptions() {
  let providers = [];
  let emailEnabled = false;
  try {
    const data = await api('/api/auth/providers');
    providers = Array.isArray(data.providers) ? data.providers : [];
    emailEnabled = Boolean(data.email);
  } catch (_) { /* 源站没有该接口：保留邮箱密码表单 */ }

  state.authProviders = providers;
  state.emailLogin = emailEnabled;
  if (providers.length || emailEnabled) {
    $('#authForm').hidden = true;
    $('#oauthBox').hidden = !providers.length;
    $$('#oauthBox [data-provider]').forEach(link => {
      link.hidden = !providers.includes(link.dataset.provider);
    });
    $('#emailForm').hidden = !emailEnabled;
    $('#emailDivider').hidden = !(providers.length && emailEnabled);
  }
  $('#gateLoading').hidden = true;
  $('#gateBody').hidden = false;
  applyI18n();
}

// ── 邮箱验证码 ──────────────────────────────────────────────────────────
function setResendCooldown(seconds) {
  const button = $('#emailResend');
  clearInterval(setResendCooldown.timer);
  let left = Math.max(0, Number(seconds) || 60);
  button.disabled = true;
  const label = value => (language === 'en' ? `Resend in ${value}s` : `${value}s 后可重新发送`);
  button.textContent = label(left);
  setResendCooldown.timer = setInterval(() => {
    left -= 1;
    if (left <= 0) {
      clearInterval(setResendCooldown.timer);
      button.disabled = false;
      button.textContent = t('重新发送');
      return;
    }
    button.textContent = label(left);
  }, 1000);
}

function requestEmailCode(email) {
  return api('/api/auth/email/start', {method: 'POST', body: JSON.stringify({email})});
}

$('#emailForm').addEventListener('submit', async event => {
  event.preventDefault();
  const email = $('#emailInput').value.trim();
  if (!email) { toast(t('请填写邮箱')); return; }
  const button = $('#emailSend');
  button.disabled = true;
  try {
    const data = await requestEmailCode(email);
    state.email = email;
    $('#emailForm').hidden = true;
    $('#emailVerifyForm').hidden = false;
    $('#codeInput').value = '';
    $('#codeInput').focus();
    toast(t('验证码已发送，10 分钟内有效'));
    setResendCooldown(data.resend_after || 60);
  } catch (error) {
    toast(error.message);
  } finally {
    button.disabled = false;
  }
});

$('#emailResend').addEventListener('click', async () => {
  if (!state.email) return;
  try {
    const data = await requestEmailCode(state.email);
    toast(t('验证码已重新发送'));
    setResendCooldown(data.resend_after || 60);
  } catch (error) {
    toast(error.message);
  }
});

$('#emailVerifyForm').addEventListener('submit', async event => {
  event.preventDefault();
  const code = $('#codeInput').value.trim();
  if (!/^\d{6}$/.test(code)) { toast(t('请输入 6 位数字验证码')); return; }
  const button = $('#emailVerifyBtn');
  button.disabled = true;
  try {
    await api('/api/auth/email/verify', {
      method: 'POST',
      body: JSON.stringify({email: state.email, code}),
    });
    await boot();
    toast(t('登录成功'));
  } catch (error) {
    toast(error.message);
  } finally {
    button.disabled = false;
  }
});

function setAuthMode(mode) {
  state.authMode = mode;
  $$('.gate-tabs button').forEach(button => button.classList.toggle('active', button.dataset.mode === mode));
  $('#authName').hidden = mode !== 'register';
  $('#authPassword').autocomplete = mode === 'register' ? 'new-password' : 'current-password';
  $('#authSubmit').textContent = mode === 'register' ? '注册并登录' : '登录';
}

$$('.gate-tabs button').forEach(button => button.addEventListener('click', () => setAuthMode(button.dataset.mode)));

$('#authForm').addEventListener('submit', async event => {
  event.preventDefault();
  const email = $('#authEmail').value.trim();
  const password = $('#authPassword').value;
  const name = $('#authName').value.trim();
  if (state.authMode === 'register' && !name) { toast('请填写昵称'); return; }
  const button = $('#authSubmit');
  button.disabled = true;
  try {
    await api(`/api/auth/${state.authMode}`, {
      method: 'POST',
      body: JSON.stringify({email, password, name}),
    });
    $('#authPassword').value = '';
    await boot();
  } catch (error) {
    toast(error.message);
  } finally {
    button.disabled = false;
  }
});

$('#topLogout').addEventListener('click', async () => {
  try { await api('/api/auth/logout', {method: 'POST', body: '{}'}); } catch (_) { /* 忽略 */ }
  state.account = null;
  showGate();
  toast(t('已退出登录'));
});

// ── 侧边栏切换 ─────────────────────────────────────────────────────────
$$('.side-btn[data-pane]').forEach(button => button.addEventListener('click', () => {
  $$('.side-btn[data-pane]').forEach(item => item.classList.toggle('active', item === button));
  $$('.acct-pane').forEach(pane => { pane.hidden = pane.dataset.pane !== button.dataset.pane; });
  if (button.dataset.pane === 'usage') loadUsage(state.days);
  if (button.dataset.pane === 'admin') loadAdmin();
}));

// ── 概览 ───────────────────────────────────────────────────────────────
function renderOverview() {
  const {user, usage, keys} = state.account;
  const quota = Number(usage.quota_monthly || 0);
  const used = Number(usage.used_this_month || 0);
  $('#ovUsed').textContent = `${number(used)} / ${number(quota)}`;
  $('#ovBar').style.width = quota ? `${Math.min(100, (used / quota) * 100)}%` : '0';
  $('#ovReset').textContent = usage.reset_at
    ? `${t('所有 Key 共享')} · ${t('额度重置：')}${day(usage.reset_at)}`
    : `${t('所有 Key 共享')} · ${t('额度重置：')}—`;
  $('#ovKeys').textContent = number(keys.length);
  const maxKeys = Number(user.max_keys || 10);
  $('#ovKeysHint').textContent = language === 'en' ? `Up to ${number(maxKeys)}` : `最多 ${number(maxKeys)} 个`;
  const mcpOn = hasCapability('mcp');
  const enabled = new Set(keys.flatMap(key => key.mcp_capabilities || []));
  $('#ovCaps').textContent = mcpOn
    ? `${enabled.size} / ${(state.account.mcp.tools || []).length || 8}`
    : '—';
  $('#ovName').textContent = user.display_name;
  $('#ovEmail').textContent = user.email;
  $('#ovCreated').textContent = day(user.created_at);
  $('#ovPlan').textContent = `${t(user.plan_label || '个人免费版')} · ${t(user.account_type === 'enterprise' ? '企业' : '个人')}`;
  $('#ovResetAt').textContent = usage.reset_at ? day(usage.reset_at) : '—';
  $('#ovQuotaRule').textContent = `${number(quota)} ${t('次/月')} · ${t('所有 API Key 共享')}`;
  const caps = state.account.capabilities;
  const hasUsage = !Array.isArray(caps) || caps.includes('usage');
  $('#ovWeek').textContent = hasUsage ? '…' : '—';
  if (hasUsage) loadUsage(7, {overview: true});
  applyI18n();
}

// ── API Key 管理 ────────────────────────────────────────────────────────
function renderKeys() {
  const keys = state.account.keys;
  const body = $('#keyTableBody');
  const mcpOn = hasCapability('mcp');
  $('#keyEmptyHint').hidden = keys.length > 0;
  body.innerHTML = keys.map(key => {
    const capabilities = key.mcp_capabilities || [];
    const accountQuota = Number(state.account.usage.quota_monthly || 0);
    const used = Number(key.used_this_month || 0);
    const percent = accountQuota ? Math.min(100, (used / accountQuota) * 100) : 0;
    const mcpBadge = capabilities.length
      ? `<span class="badge on">${t('已开通')} ${capabilities.length} ${t('项')}</span>`
      : `<span class="badge off">${t('未开通')}</span>`;
    const mcpCell = mcpOn ? `<td data-label="MCP 开通">${mcpBadge}</td>` : '';
    const capsButton = mcpOn
      ? `<button class="btn btn-sm" data-caps="${esc(key.id)}">${capabilities.length ? t('管理') : t('开通')}</button>`
      : '';
    return `<tr>
      <td data-label="名称">${esc(key.name)}</td>
      <td data-label="前缀"><code>${esc(key.prefix)}…</code></td>
      <td data-label="本月调用">
        <div>${number(used)} ${t('次')}</div>
        <div class="bar"><i style="width:${percent}%"></i></div>
      </td>
      <td data-label="QPS">${number(key.qps)}</td>
      ${mcpCell}
      <td data-label="创建时间">${day(key.created_at)}</td>
      <td data-label="操作">
        ${capsButton}
        <button class="btn btn-sm btn-danger" data-revoke="${esc(key.id)}">${t('撤销')}</button>
      </td>
    </tr>`;
  }).join('');

  body.querySelectorAll('[data-caps]').forEach(button => button.addEventListener('click', () => {
    const key = state.account.keys.find(item => item.id === button.dataset.caps);
    if (key) openCapsModal(key);
  }));
  applyI18n();
  body.querySelectorAll('[data-revoke]').forEach(button => button.addEventListener('click', async () => {
    if (!window.confirm(t('撤销后该 Key 将立即失效（含 MCP），确定继续？'))) return;
    try {
      await api(`/api/account/keys/${encodeURIComponent(button.dataset.revoke)}/revoke`, {method: 'POST', body: '{}'});
      await refreshAccount();
      toast(t('撤销后该 Key 将立即失效（含 MCP），确定继续？').startsWith('This') ? 'Key revoked' : 'Key 已撤销');
    } catch (error) { toast(error.message); }
  }));
}

// ── 创建 API Key：极简命名弹窗 ─────────────────────────────────────────
function openKeyNameModal() {
  $('#keyNameInput').value = '';
  $('#keyNameError').textContent = '';
  $('#keyNameModal').hidden = false;
  $('#keyNameInput').focus();
}

function closeKeyNameModal() {
  $('#keyNameModal').hidden = true;
}

$('#createKeyBtn').addEventListener('click', openKeyNameModal);
$('#keyNameCancel').addEventListener('click', closeKeyNameModal);
$('#keyNameModal').addEventListener('click', event => {
  if (event.target === $('#keyNameModal')) closeKeyNameModal();
});

$('#keyNameForm').addEventListener('submit', async event => {
  event.preventDefault();
  const name = $('#keyNameInput').value.trim().slice(0, 80) || t('默认 API Key');
  const submit = $('#keyNameSubmit');
  submit.disabled = true;
  $('#keyNameError').textContent = '';
  try {
    const data = await api('/api/account/keys', {method: 'POST', body: JSON.stringify({name})});
    closeKeyNameModal();
    $('#keyRevealValue').textContent = data.key;
    $('#keyReveal').hidden = false;
    await refreshAccount();
    toast(t('Key 已创建，请立即复制'));
  } catch (error) {
    $('#keyNameError').textContent = error.message;
  } finally {
    submit.disabled = false;
  }
});

$('#copyNewKey').addEventListener('click', async () => {
  const ok = await copyText($('#keyRevealValue').textContent);
  toast(ok ? t('已复制到剪贴板') : t('复制失败，请手动选择'));
});

async function refreshAccount() {
  const account = await api('/api/account');
  showApp(account);
  if (!$('#acctMain').hidden && !$('.acct-pane[data-pane="usage"]').hidden) loadUsage(state.days);
}

// ── MCP 能力开通 ────────────────────────────────────────────────────────
function openCapsModal(key) {
  state.capsKey = key;
  $('#capsKeyName').textContent = key.name;
  const enabled = new Set(key.mcp_capabilities || []);
  $('#capsList').innerHTML = (state.account.mcp.tools || []).map(tool => `
    <label title="${esc(language === 'en' ? (TOOL_EN[tool.name] || tool.description) : tool.description)}"><input type="checkbox" value="${esc(tool.name)}" ${enabled.has(tool.name) ? 'checked' : ''}>
    <span><code>${esc(tool.name)}</code><br><small class="hint">${esc(language === 'en' ? (TOOL_EN[tool.name] || tool.description) : tool.description)}</small></span></label>`).join('');
  $('#capsModal').hidden = false;
  applyI18n();
}

$('#capsAll').addEventListener('click', () => $$('#capsList input').forEach(input => { input.checked = true; }));
$('#capsNone').addEventListener('click', () => $$('#capsList input').forEach(input => { input.checked = false; }));
$('#capsCancel').addEventListener('click', () => { $('#capsModal').hidden = true; });
$('#capsModal').addEventListener('click', event => {
  if (event.target === $('#capsModal')) $('#capsModal').hidden = true;
});
$('#capsSave').addEventListener('click', async () => {
  if (!state.capsKey) return;
  const capabilities = $$('#capsList input:checked').map(input => input.value);
  try {
    await api(`/api/account/keys/${encodeURIComponent(state.capsKey.id)}/mcp`, {
      method: 'POST',
      body: JSON.stringify({capabilities}),
    });
    $('#capsModal').hidden = true;
    await refreshAccount();
    toast(language === 'en'
      ? (capabilities.length ? `Enabled ${capabilities.length} MCP tools` : 'Disabled all MCP tools for this key')
      : (capabilities.length ? `已开通 ${capabilities.length} 项 MCP 能力` : '已关闭该 Key 的全部 MCP 能力'));
  } catch (error) { toast(error.message); }
});

// ── 申请审核（管理员）─────────────────────────────────────────────────
const PLAN_STATUS = {
  pending: {label: '待审核', cls: 'off'},
  approved: {label: '已通过', cls: 'on'},
  rejected: {label: '已驳回', cls: 'rejected'},
};
const PLAN_LABEL = {
  personal_free: '个人免费版', enterprise_free: '企业免费版',
  enterprise_pro: '企业专业版', enterprise_scale: '企业旗舰版',
};

async function loadAdmin() {
  try {
    const data = await api('/api/admin/applications');
    const applications = data.applications || [];
    const counts = data.counts || {};
    $('#adminPending').textContent = number(counts.pending || 0);
    $('#adminApproved').textContent = number(counts.approved || 0);
    $('#adminRejected').textContent = number(counts.rejected || 0);
    $('#adminEmptyHint').hidden = applications.length > 0;
    $('#adminTableBody').innerHTML = applications.map(app => {
      const status = PLAN_STATUS[app.status] || {label: app.status, cls: ''};
      const actions = app.status === 'pending'
        ? `<button class="btn btn-sm" data-admin="${app.id}" data-status="approved">通过</button>
           <button class="btn btn-sm btn-danger" data-admin="${app.id}" data-status="rejected">驳回</button>`
        : '—';
      return `<tr>
        <td>#${app.id}</td>
        <td><div>${esc(app.name)}</div><small class="cell-sub">${esc(app.contact)}</small></td>
        <td>${t(app.type === 'enterprise' ? '企业' : '个人')} · ${esc(t(PLAN_LABEL[app.plan] || app.plan))}</td>
        <td class="cell-desc" title="${esc(app.description || '')}">${esc(app.description || '—')}</td>
        <td><span class="badge ${status.cls}">${esc(t(status.label))}</span></td>
        <td>${day(app.created_at)}</td>
        <td>${actions}</td>
      </tr>`;
    }).join('');

    $('#adminTableBody').querySelectorAll('[data-admin]').forEach(button => {
      button.addEventListener('click', async () => {
        const approved = button.dataset.status === 'approved';
        if (!window.confirm(t(approved ? '确认通过该申请？' : '确认驳回该申请？'))) return;
        try {
          const result = await api(`/api/admin/applications/${encodeURIComponent(button.dataset.admin)}`,
            {method: 'POST', body: JSON.stringify({status: button.dataset.status})});
          await loadAdmin();
          toast(t(result.email && result.email.sent ? '已更新，并已发送邮件通知' : '已更新（未发送邮件）'));
        } catch (error) { toast(error.message); }
      });
    });
    applyI18n();
  } catch (error) {
    toast(error.message);
  }
}

$('#adminRefresh').addEventListener('click', loadAdmin);

// ── 使用统计 ────────────────────────────────────────────────────────────
$('#rangeTabs').addEventListener('click', event => {
  const button = event.target.closest('button[data-days]');
  if (!button) return;
  state.days = Number(button.dataset.days);
  $$('#rangeTabs button').forEach(item => item.classList.toggle('active', item === button));
  loadUsage(state.days);
});

async function loadUsage(days, options = {}) {
  try {
    const usage = await api(`/api/account/usage?days=${days}`);
    if (options.overview) {
      $('#ovWeek').textContent = number(usage.totals.api_calls + usage.totals.mcp_calls);
      return;
    }
    state.usage = usage;
    renderUsage(usage);
  } catch (error) {
    if (!options.overview) toast(error.message);
  }
}

function renderUsage(usage) {
  $('#stApi').textContent = number(usage.totals.api_calls);
  $('#stMcp').textContent = number(usage.totals.mcp_calls);
  $('#stProto').textContent = number(usage.totals.protocol_calls);
  $('#stAll').textContent = number(usage.totals.all_calls);
  $('#usageRange').textContent = `${t('近')} ${usage.days} ${t('天')}`;

  const kindLabel = {api: t('REST API'), mcp: t('MCP 调用'), mcp_protocol: t('协议请求')};
  const rows = usage.by_capability || [];
  $('#capEmptyHint').hidden = rows.length > 0;
  $('#capTableBody').innerHTML = rows.map(row => `<tr>
    <td><span class="badge">${esc(kindLabel[row.kind] || row.kind)}</span></td>
    <td><code>${esc(row.capability || '—')}</code></td>
    <td>${number(row.calls)}</td>
  </tr>`).join('');

  const daily = usage.daily || [];
  const max = Math.max(1, ...daily.map(item => Number(item.api_calls) + Number(item.mcp_calls)));
  $('#dailyChart').innerHTML = daily.length ? daily.map(item => {
    const api = Number(item.api_calls);
    const mcp = Number(item.mcp_calls);
    const totalHeight = Math.round(((api + mcp) / max) * 110);
    const mcpHeight = Math.round((mcp / max) * 110);
    return `<div class="bar-col" title="${esc(item.day)} · API ${api} · MCP ${mcp}">
      <i class="mcp" style="height:${mcpHeight}px"></i>
      <i style="height:${Math.max(0, totalHeight - mcpHeight)}px"></i>
      <span>${esc(item.day.slice(5))}</span>
    </div>`;
  }).join('') : '<div class="empty">所选时间范围内还没有调用记录。</div>';
  applyI18n();
}

// ── 果真MCP ─────────────────────────────────────────────────────────────
function renderMcp() {
  const mcp = state.account.mcp || {};
  $('#mcpEndpoint').textContent = mcp.endpoint || '—';
  $('#toolList').innerHTML = (mcp.tools || []).map(tool => `
    <li><strong>${esc(tool.name)}</strong><small>${esc(language === 'en' ? (TOOL_EN[tool.name] || tool.description) : tool.description)}</small></li>`).join('');
  const config = {
    mcpServers: {
      guozhen: {
        type: 'streamable-http',
        url: mcp.endpoint || '',
        headers: {'x-api-key': language === 'en' ? '<your API key>' : '<你的 API Key>'},
      },
    },
  };
  $('#clientConfig').textContent = JSON.stringify(config, null, 2);
  applyI18n();
}

document.addEventListener('click', async event => {
  const button = event.target.closest('[data-copy-target]');
  if (!button) return;
  const target = document.getElementById(button.dataset.copyTarget);
  const ok = await copyText(target.textContent.trim());
  toast(ok ? t('已复制到剪贴板') : t('复制失败，请手动选择'));
});

// ── 启动 ───────────────────────────────────────────────────────────────
async function boot() {
  try {
    const account = await api('/api/account');
    showApp(account);
  } catch (_) {
    showGate();
  }
}

$('#langBtn').addEventListener('click', () => setLanguage(language === 'en' ? 'zh' : 'en'));

showAuthError();
setupAuthOptions();
applyI18n();
boot();
