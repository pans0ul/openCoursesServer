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
};

function toast(message) {
  const el = $('#toast');
  el.textContent = message;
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

// ── 登录 / 注册 ─────────────────────────────────────────────────────────
function showGate() {
  $('#authGate').hidden = false;
  $('#acctSide').hidden = true;
  $('#acctMain').hidden = true;
  $('#topUser').hidden = true;
  $('#topLogout').hidden = true;
}

function showApp(account) {
  state.account = account;
  $('#authGate').hidden = true;
  $('#acctSide').hidden = false;
  $('#acctMain').hidden = false;
  $('#topUser').hidden = false;
  $('#topLogout').hidden = false;
  $('#topEmail').textContent = account.user.email;
  $('#topAvatar').textContent = (account.user.display_name || 'G').trim().charAt(0).toUpperCase();
  renderOverview();
  renderKeys();
  renderMcp();
}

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
  toast('已退出登录');
});

// ── 侧边栏切换 ─────────────────────────────────────────────────────────
$$('.side-btn[data-pane]').forEach(button => button.addEventListener('click', () => {
  $$('.side-btn[data-pane]').forEach(item => item.classList.toggle('active', item === button));
  $$('.acct-pane').forEach(pane => { pane.hidden = pane.dataset.pane !== button.dataset.pane; });
  if (button.dataset.pane === 'usage') loadUsage(state.days);
}));

// ── 概览 ───────────────────────────────────────────────────────────────
function renderOverview() {
  const {user, usage, keys} = state.account;
  const quota = Number(usage.quota_monthly || 0);
  const used = Number(usage.used_this_month || 0);
  $('#ovUsed').textContent = `${number(used)} / ${number(quota)}`;
  $('#ovBar').style.width = quota ? `${Math.min(100, (used / quota) * 100)}%` : '0';
  $('#ovReset').textContent = usage.reset_at
    ? `所有 Key 共享 · 额度重置：${day(usage.reset_at)}`
    : '所有 Key 共享 · 额度按自然月重置';
  $('#ovKeys').textContent = number(keys.length);
  const enabled = new Set(keys.flatMap(key => key.mcp_capabilities || []));
  $('#ovCaps').textContent = `${enabled.size} / ${(state.account.mcp.tools || []).length || 8}`;
  $('#ovName').textContent = user.display_name;
  $('#ovEmail').textContent = user.email;
  $('#ovCreated').textContent = day(user.created_at);
  $('#ovResetAt').textContent = usage.reset_at ? day(usage.reset_at) : '—';
  $('#ovQuotaRule').textContent = `${number(quota)} 次/月 · 所有 API Key 共享`;
  $('#ovWeek').textContent = '…';
  loadUsage(7, {overview: true});
}

// ── API Key 管理 ────────────────────────────────────────────────────────
function renderKeys() {
  const keys = state.account.keys;
  const body = $('#keyTableBody');
  $('#keyEmptyHint').hidden = keys.length > 0;
  body.innerHTML = keys.map(key => {
    const capabilities = key.mcp_capabilities || [];
    const accountQuota = Number(state.account.usage.quota_monthly || 0);
    const used = Number(key.used_this_month || 0);
    const percent = accountQuota ? Math.min(100, (used / accountQuota) * 100) : 0;
    const mcpBadge = capabilities.length
      ? `<span class="badge on">已开通 ${capabilities.length} 项</span>`
      : '<span class="badge off">未开通</span>';
    return `<tr>
      <td>${esc(key.name)}</td>
      <td><code>${esc(key.prefix)}…</code></td>
      <td>
        <div>${number(used)} 次</div>
        <div class="bar" style="margin:6px 0 0"><i style="width:${percent}%"></i></div>
      </td>
      <td>${number(key.qps)}</td>
      <td>${mcpBadge}</td>
      <td>${day(key.created_at)}</td>
      <td style="white-space:nowrap">
        <button class="btn btn-sm" data-caps="${esc(key.id)}">${capabilities.length ? '管理' : '开通'}</button>
        <button class="btn btn-sm btn-danger" data-revoke="${esc(key.id)}">撤销</button>
      </td>
    </tr>`;
  }).join('');

  body.querySelectorAll('[data-caps]').forEach(button => button.addEventListener('click', () => {
    const key = state.account.keys.find(item => item.id === button.dataset.caps);
    if (key) openCapsModal(key);
  }));
  body.querySelectorAll('[data-revoke]').forEach(button => button.addEventListener('click', async () => {
    if (!window.confirm('撤销后该 Key 将立即失效（含 MCP），确定继续？')) return;
    try {
      await api(`/api/account/keys/${encodeURIComponent(button.dataset.revoke)}/revoke`, {method: 'POST', body: '{}'});
      await refreshAccount();
      toast('Key 已撤销');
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
  const name = $('#keyNameInput').value.trim().slice(0, 80) || '默认 API Key';
  const submit = $('#keyNameSubmit');
  submit.disabled = true;
  $('#keyNameError').textContent = '';
  try {
    const data = await api('/api/account/keys', {method: 'POST', body: JSON.stringify({name})});
    closeKeyNameModal();
    $('#keyRevealValue').textContent = data.key;
    $('#keyReveal').hidden = false;
    await refreshAccount();
    toast('Key 已创建，请立即复制');
  } catch (error) {
    $('#keyNameError').textContent = error.message;
  } finally {
    submit.disabled = false;
  }
});

$('#copyNewKey').addEventListener('click', async () => {
  const ok = await copyText($('#keyRevealValue').textContent);
  toast(ok ? '已复制到剪贴板' : '复制失败，请手动选择');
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
    <label title="${esc(tool.description)}"><input type="checkbox" value="${esc(tool.name)}" ${enabled.has(tool.name) ? 'checked' : ''}>
    <span><code>${esc(tool.name)}</code><br><small class="hint">${esc(tool.description)}</small></span></label>`).join('');
  $('#capsModal').hidden = false;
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
    toast(capabilities.length ? `已开通 ${capabilities.length} 项 MCP 能力` : '已关闭该 Key 的全部 MCP 能力');
  } catch (error) { toast(error.message); }
});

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
  $('#usageRange').textContent = `近 ${usage.days} 天`;

  const kindLabel = {api: 'REST API', mcp: 'MCP 调用', mcp_protocol: '协议请求'};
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
}

// ── 果真MCP ─────────────────────────────────────────────────────────────
function renderMcp() {
  const mcp = state.account.mcp || {};
  $('#mcpEndpoint').textContent = mcp.endpoint || '—';
  $('#toolList').innerHTML = (mcp.tools || []).map(tool => `
    <li><strong>${esc(tool.name)}</strong><small>${esc(tool.description)}</small></li>`).join('');
  const config = {
    mcpServers: {
      guozhen: {
        type: 'streamable-http',
        url: mcp.endpoint || '',
        headers: {'x-api-key': '<你的 API Key>'},
      },
    },
  };
  $('#clientConfig').textContent = JSON.stringify(config, null, 2);
}

document.addEventListener('click', async event => {
  const button = event.target.closest('[data-copy-target]');
  if (!button) return;
  const target = document.getElementById(button.dataset.copyTarget);
  const ok = await copyText(target.textContent.trim());
  toast(ok ? '已复制到剪贴板' : '复制失败，请手动选择');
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

setAuthMode('login');
boot();
