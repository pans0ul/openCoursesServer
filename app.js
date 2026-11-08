'use strict';

// ── 平台配置 ──────────────────────────────────────────────────────────────
const PLATFORMS = [
  {name:'B站公开课',  short:'B站',    mark:'B', color:'#fb7299', url:'https://www.bilibili.com/',    desc:'B站公开课与大学课程'},
  {name:'YouTube',    short:'YouTube',mark:'▶', color:'#ff0000', url:'https://www.youtube.com/',     desc:'全球公开课与名校讲座'},
  {name:'中国大学MOOC',short:'MOOC',  mark:'大',color:'#e85b51', url:'https://www.icourse163.org/',  desc:'高校精品在线课程'},
  {name:'爱课程',     short:'爱课程', mark:'爱',color:'#5a8cc4', url:'https://www.icourses.cn/',     desc:'国家级课程资源'},
  {name:'学堂在线',   short:'学堂',   mark:'堂',color:'#42a17c', url:'https://www.xuetangx.com/',    desc:'清华发起的慕课平台'},
];

// ── 套餐配置 ──────────────────────────────────────────────────────────────
const PLAN_LABELS = {
  personal_free:    {label:'个人免费版', quota:'1,000 次/月',  price:'免费', type:'personal'},
  enterprise_free:  {label:'企业免费版', quota:'10,000 次/月', price:'免费', type:'enterprise'},
  enterprise_pro:   {label:'企业专业版', quota:'100,000 次/月',price:'¥299/月',type:'enterprise'},
  enterprise_scale: {label:'企业旗舰版', quota:'无限制',        price:'¥999/月',type:'enterprise'},
};

// ── 工具 ──────────────────────────────────────────────────────────────────
const esc = s => String(s||'').replace(/[&<>"']/g,
  c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));

const platformFor = name => PLATFORMS.find(p=>p.name===name) || PLATFORMS[0];

function toast(msg) {
  const t = document.querySelector('#toast');
  t.textContent = msg; t.classList.add('show');
  clearTimeout(window._toastTimer);
  window._toastTimer = setTimeout(() => t.classList.remove('show'), 3600);
}

function buildTimestampUrl(url, platform, seconds) {
  if (platform === 'B站公开课') return url + (url.includes('?') ? '&' : '?') + 't=' + seconds;
  if (platform === 'YouTube')   return url + (url.includes('?') ? '&' : '?') + 't=' + seconds + 's';
  return url + '#t=' + seconds;
}
const supportsDeeplink = p => p === 'B站公开课' || p === 'YouTube';

// ── 封面 ──────────────────────────────────────────────────────────────────
function coverHtml(course, cls='') {
  const p = platformFor(course.platform);
  if (course.cover_url) {
    return `<img src="${esc(course.cover_url)}" alt="${esc(course.title)}"
              onerror="this.style.display='none';this.nextElementSibling.style.display='flex'"
              class="${cls}" loading="lazy">
            <div class="cover-fallback" style="display:none;background:${p.color}">${p.mark}</div>`;
  }
  return `<div class="cover-fallback" style="background:${p.color}">${p.mark}</div>`;
}

// ── 状态 ──────────────────────────────────────────────────────────────────
let query = '', category = '全部', sort = '推荐';
let saved = new Set(), courses = [], sources = [];
let applyType = 'personal', selectedPlan = 'personal_free';

// ── DOM refs ──────────────────────────────────────────────────────────────
const grid        = document.querySelector('#courseGrid');
const titleEl     = document.querySelector('#resultsTitle');
const descEl      = document.querySelector('#resultsDesc');
const summaryEl   = document.querySelector('#searchSummary');
const emptyEl     = document.querySelector('#emptyState');
const kickerEl    = document.querySelector('#resultKicker');
const subHitsEl   = document.querySelector('#subtitleHits');

// ── 字幕命中区 ────────────────────────────────────────────────────────────
function renderSubtitleHits(hits) {
  if (!hits || hits.length === 0) { subHitsEl.hidden = true; return; }
  subHitsEl.hidden = false;
  subHitsEl.innerHTML = `
    <div class="section-heading" style="margin-bottom:14px">
      <div>
        <div class="section-kicker">SUBTITLE SEARCH <span>·</span> 字幕命中</div>
        <h2 style="font-size:1.25rem;margin:4px 0">在视频字幕里找到 ${hits.length} 处匹配</h2>
        <p style="color:var(--text-2);font-size:.88rem;margin:0">点击时间戳直接跳到视频对应进度</p>
      </div>
    </div>
    <div style="display:flex;flex-direction:column;gap:8px">
      ${hits.map(h => {
        const secs = Math.floor((h.start_ms||0)/1000);
        const p    = platformFor(h.platform);
        const link = buildTimestampUrl(h.course_url, h.platform, secs);
        const can  = supportsDeeplink(h.platform);
        return `<div class="sub-hit">
          ${h.cover_url ? `<img src="${esc(h.cover_url)}" class="sub-cover" loading="lazy" onerror="this.style.display='none'">` : ''}
          <a class="sub-ts" href="${esc(link)}" target="_blank" rel="noopener"
             onclick="toast('${can ? '▶ 跳转到 '+h.time : '请手动定位到 '+h.time}')">
            ▶ ${esc(h.time)}
          </a>
          <div class="sub-body">
            <p class="sub-text">${esc(h.text)}</p>
            <p class="sub-meta">
              <span class="sub-ptag" style="background:${p.color}22;color:${p.color}">${esc(h.platform)}</span>
              ${esc(h.course_title)}
            </p>
          </div>
          <a class="sub-jump" href="${esc(h.course_url)}" target="_blank" rel="noopener" title="前往课程">↗</a>
        </div>`;
      }).join('')}
    </div>`;
}

// ── 主搜索 ────────────────────────────────────────────────────────────────
async function load() {
  grid.innerHTML = '<div class="loading-state">正在查询课程索引…</div>';
  subHitsEl.hidden = true;

  try {
    const params = new URLSearchParams({q: query, category: category === '全部' ? '' : category});
    const [courseData, subData] = await Promise.all([
      fetch(`/api/search?${params}`).then(r => { if (!r.ok) throw Error('索引服务暂不可用'); return r.json(); }),
      query
        ? fetch(`/api/search_subtitles?${new URLSearchParams({q: query, limit: 30})}`).then(r=>r.json()).catch(()=>({results:[]}))
        : Promise.resolve({results:[]}),
    ]);
    courses = courseData.results || [];
    renderSubtitleHits(subData.results || []);
    render();
  } catch(e) {
    courses = [];
    grid.hidden = true;
    emptyEl.hidden = false;
    emptyEl.querySelector('h3').textContent = '课程索引服务未连接';
    emptyEl.querySelector('p').textContent = '请先运行 python3 ingest_bilibili.py 同步课程，再启动 python3 server.py。';
    toast(e.message);
  }
}

function render() {
  let found = [...courses];
  if (sort === '最新') found.reverse();
  if (sort === '字幕命中') found.sort((a,b) => (b.hits||[]).length - (a.hits||[]).length);

  if (query) {
    titleEl.textContent = `"${query}" 相关课程`;
    descEl.textContent  = '搜索课程标题；字幕命中见上方。';
    kickerEl.innerHTML  = 'SEARCH RESULTS <span>·</span> 搜索结果';
    summaryEl.hidden    = false;
    summaryEl.innerHTML = `找到 <strong>${found.length}</strong> 门相关课程 · 字幕命中见上方 · 点击跳转原平台`;
  } else {
    titleEl.textContent = category === '全部' ? '值得花时间的好课程' : `${esc(category)} · 课程索引`;
    descEl.textContent  = '来自可信赖的高校与公开课平台，点击即可前往学习。';
    kickerEl.innerHTML  = 'OPEN CATALOG <span>·</span> 实时索引';
    summaryEl.hidden    = true;
  }

  grid.innerHTML = found.map((c, i) => {
    const p    = platformFor(c.platform);
    const hit  = (c.hits||[])[0];
    const secs = hit ? hit[0].split(':').reduce((n,x)=>n*60+Number(x),0) : 0;
    return `<article class="course-card">
      <a href="${esc(c.url)}" target="_blank" rel="noopener" aria-label="前往${esc(c.platform)}：${esc(c.title)}">
        <div class="course-cover">
          ${coverHtml(c)}
          <span class="cover-play">▶</span>
        </div>
      </a>
      <div class="course-body">
        <div class="course-tags">
          <span class="platform-tag" style="background:${p.color}22;color:${p.color}">${esc(c.platform)}</span>
          <span class="subject-tag">${esc(c.category||'公开课')}</span>
        </div>
        <h3>${esc(c.title)}</h3>
        <p class="teacher">${esc([c.teacher,c.institution].filter(Boolean).join(' · ')||'来源平台公开课程')}</p>
        ${hit ? `<p class="teacher subtitle-excerpt">字幕命中：${esc(hit[1])}</p>` : ''}
        <div class="card-bottom">
          <span class="subtitle-count"><span>▤</span>${(c.hits||[]).length ? `${c.hits.length} 条字幕命中` : '字幕尚未接入'}</span>
          <div class="card-actions">
            ${hit ? `<button class="timestamp-button"
              data-url="${esc(c.url)}" data-platform="${esc(c.platform)}"
              data-time="${esc(hit[0])}" data-seconds="${secs}">▶ ${esc(hit[0])}</button>` : ''}
            <button class="save-button" data-save="${esc(c.title)}" aria-label="收藏">
              ${saved.has(c.title) ? '♥' : '♡'}
            </button>
          </div>
        </div>
      </div>
    </article>`;
  }).join('');

  grid.hidden  = found.length === 0;
  emptyEl.hidden = found.length > 0;
  if (found.length === 0) {
    emptyEl.querySelector('h3').textContent = query ? '没有找到相关课程' : '暂无课程';
    emptyEl.querySelector('p').textContent  = query ? '换个关键词试试。' : '先运行同步命令获取课程。';
  }
  document.querySelector('#loadMore').parentElement.hidden = !!query || category !== '全部';

  grid.querySelectorAll('.timestamp-button').forEach(b => b.addEventListener('click', () => {
    const {time, seconds, platform, url} = b.dataset;
    const link = buildTimestampUrl(url, platform, Number(seconds));
    toast(supportsDeeplink(platform) ? `▶ 跳转到 ${time}` : `请手动定位到 ${time}`);
    window.open(link, '_blank', 'noopener');
  }));
  grid.querySelectorAll('.save-button').forEach(b => b.addEventListener('click', () => {
    const n = b.dataset.save;
    saved.has(n) ? saved.delete(n) : saved.add(n);
    render();
  }));
}

// ── 平台列表 ──────────────────────────────────────────────────────────────
function renderSources() {
  document.querySelector('#platformList').innerHTML = PLATFORMS.map(p => {
    const src  = sources.find(s => s.label === p.name);
    const live = src?.status === 'live';
    return `<a class="platform-card" href="${p.url}" target="_blank" rel="noopener">
      <span class="platform-logo" style="background:${p.color}">${p.mark}</span>
      <span>
        <strong>${p.short}</strong>
        <small>${live ? '已接入' : src?.status === 'authorization_required' ? '待平台授权' : p.desc}</small>
      </span>
      <span class="platform-arrow">↗</span>
    </a>`;
  }).join('');
}

async function loadSources() {
  try {
    const h = await fetch('/api/health').then(r => r.json());
    sources = h.sources || [];
    document.querySelector('#subtitleCount').textContent = Number(h.subtitle_segments||0).toLocaleString();
    renderSources();
  } catch { renderSources(); }
}

// ── 申请接入 ──────────────────────────────────────────────────────────────
function renderPlans(type) {
  const container = document.querySelector('#applyPlans');
  const plans = Object.entries(PLAN_LABELS).filter(([,v]) => type === 'personal' ? v.type === 'personal' : v.type === 'enterprise');
  if (type === 'personal') selectedPlan = 'personal_free';
  else selectedPlan = 'enterprise_free';
  container.innerHTML = plans.map(([key, v]) => `
    <div class="plan-card ${key === selectedPlan ? 'active' : ''}" data-plan="${key}" onclick="selectPlan('${key}')">
      <h4>${v.label}</h4>
      <div class="plan-quota">${v.quota}</div>
      <div class="plan-price">${v.price}</div>
    </div>`).join('');
}
window.selectPlan = key => {
  selectedPlan = key;
  document.querySelectorAll('.plan-card').forEach(c => c.classList.toggle('active', c.dataset.plan === key));
};

document.querySelector('#applyBtn').addEventListener('click', () => {
  document.querySelector('#applyModal').classList.remove('hidden');
  renderPlans('personal');
});
document.querySelector('#applyClose').addEventListener('click', () => {
  document.querySelector('#applyModal').classList.add('hidden');
  document.querySelector('#applySuccess').classList.add('hidden');
  document.querySelector('#applyForm').style.display = '';
});
document.querySelectorAll('.apply-tab').forEach(t => t.addEventListener('click', () => {
  document.querySelectorAll('.apply-tab').forEach(x => x.classList.remove('active'));
  t.classList.add('active');
  applyType = t.dataset.type;
  renderPlans(applyType);
}));

document.querySelector('#applySubmit').addEventListener('click', async () => {
  const name    = document.querySelector('#applyName').value.trim();
  const contact = document.querySelector('#applyContact').value.trim();
  if (!name || !contact) { toast('姓名和邮箱为必填项'); return; }
  const body = {
    type:         applyType,
    name,
    contact,
    platform:     document.querySelector('#applyPlatform').value.trim(),
    api_endpoint: document.querySelector('#applyEndpoint').value.trim(),
    description:  document.querySelector('#applyDesc').value.trim(),
    plan:         selectedPlan,
  };
  try {
    const res = await fetch('/api/apply', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(body)});
    const data = await res.json();
    if (!res.ok) { toast(data.error || '提交失败'); return; }
    document.querySelector('#applyForm').style.display = 'none';
    document.querySelector('#applySuccessMsg').textContent =
      `申请编号 #${data.app_id}，套餐：${data.plan?.label || ''}，我们将在 1-3 个工作日内通过邮件回复。`;
    document.querySelector('#applySuccess').classList.remove('hidden');
  } catch(e) {
    toast('网络错误，请稍后重试');
  }
});

// ── Agent 对话 ────────────────────────────────────────────────────────────
const agentBtn   = document.querySelector('#agentBtn');
const agentPanel = document.querySelector('#agentPanel');
const agentMsgs  = document.querySelector('#agentMsgs');
const agentInput = document.querySelector('#agentInput');

agentBtn.addEventListener('click', () => {
  agentPanel.classList.remove('hidden');
  agentBtn.classList.add('hidden');
  agentInput.focus();
});
document.querySelector('#agentClose').addEventListener('click', () => {
  agentPanel.classList.add('hidden');
  agentBtn.classList.remove('hidden');
});

function addMsg(text, role='bot') {
  const div = document.createElement('div');
  div.className = `msg ${role}`;
  div.textContent = text;
  agentMsgs.appendChild(div);
  agentMsgs.scrollTop = agentMsgs.scrollHeight;
  return div;
}

async function sendAgentMessage() {
  const msg = agentInput.value.trim();
  if (!msg) return;
  agentInput.value = '';
  addMsg(msg, 'user');
  const typing = addMsg('正在思考…', 'bot typing');
  try {
    const res = await fetch('/api/agent', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({message: msg}),
    });
    const data = await res.json();
    typing.remove();
    if (data.error) { addMsg('抱歉，' + data.error); return; }
    addMsg(data.reply);
    // 如果有关联课程，展示小卡片
    if (data.courses && data.courses.length > 0) {
      const ref = document.createElement('div');
      ref.style.cssText = 'display:flex;flex-direction:column;gap:5px;margin-top:4px;align-self:flex-start;width:88%';
      ref.innerHTML = data.courses.map(c => {
        const p = platformFor(c.platform);
        return `<a href="${esc(c.url)}" target="_blank" rel="noopener"
          style="display:flex;align-items:center;gap:8px;background:var(--bg);
                 border:1px solid var(--border);border-radius:8px;padding:7px 10px;
                 text-decoration:none;color:var(--text-1);font-size:.8rem">
          ${c.cover_url ? `<img src="${esc(c.cover_url)}" style="width:40px;height:28px;object-fit:cover;border-radius:4px;flex-shrink:0" loading="lazy" onerror="this.style.display='none'">` : `<span style="width:28px;height:28px;border-radius:4px;background:${p.color};color:#fff;display:flex;align-items:center;justify-content:center;font-weight:700;font-size:.75rem;flex-shrink:0">${p.mark}</span>`}
          <span style="flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(c.title)}</span>
          <span style="color:${p.color};font-size:.7rem;flex-shrink:0">${esc(c.platform)}</span>
        </a>`;
      }).join('');
      agentMsgs.appendChild(ref);
      agentMsgs.scrollTop = agentMsgs.scrollHeight;
    }
  } catch(e) {
    typing.remove();
    addMsg('网络错误，请稍后重试。');
  }
}

document.querySelector('#agentSend').addEventListener('click', sendAgentMessage);
agentInput.addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); sendAgentMessage(); } });

// ── 搜索事件 ──────────────────────────────────────────────────────────────
document.querySelector('#searchForm').addEventListener('submit', e => {
  e.preventDefault();
  query = document.querySelector('#searchInput').value.trim();
  load();
  document.querySelector('#resultsSection').scrollIntoView({behavior:'smooth', block:'start'});
});
document.querySelectorAll('.popular button').forEach(b => b.addEventListener('click', () => {
  document.querySelector('#searchInput').value = b.dataset.query;
  query = b.dataset.query;
  load();
  document.querySelector('#resultsSection').scrollIntoView({behavior:'smooth'});
}));
document.querySelectorAll('.category').forEach(b => b.addEventListener('click', () => {
  document.querySelectorAll('.category').forEach(x => x.classList.remove('active'));
  b.classList.add('active'); category = b.dataset.category; load();
}));
document.querySelectorAll('.view-tabs button').forEach(b => b.addEventListener('click', () => {
  document.querySelectorAll('.view-tabs button').forEach(x => x.classList.remove('selected'));
  b.classList.add('selected'); sort = b.dataset.view; render();
}));
document.querySelector('#clearSearch').addEventListener('click', () => {
  query = ''; category = '全部';
  document.querySelector('#searchInput').value = '';
  document.querySelectorAll('.category').forEach(x => x.classList.toggle('active', x.dataset.category === '全部'));
  load();
});
document.querySelector('#filterBtn').addEventListener('click', () => toast('选择上方分类即可筛选课程'));
document.querySelector('#loadMore').addEventListener('click', () => toast('运行同步命令后会自动更新课程列表'));
document.querySelector('#demoSearch').addEventListener('click', () => {
  document.querySelector('#searchInput').value = '特征向量';
  query = '特征向量'; load();
  document.querySelector('#resultsSection').scrollIntoView({behavior:'smooth'});
});

const loginModal = document.querySelector('#loginModal');
document.querySelector('#loginBtn').addEventListener('click', () => loginModal.hidden = false);
document.querySelector('#closeModal').addEventListener('click', () => loginModal.hidden = true);
loginModal.addEventListener('click', e => { if (e.target === loginModal) loginModal.hidden = true; });
document.querySelector('#modalSubmit').addEventListener('click', () => toast('演示版本暂未开放账号服务'));
document.querySelector('#menuBtn').addEventListener('click', () => toast('发现课程 · 字幕搜索 · 课程平台'));

document.addEventListener('keydown', e => {
  if ((e.metaKey||e.ctrlKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); document.querySelector('#searchInput').focus(); }
  if (e.key === 'Escape') {
    loginModal.hidden = true;
    document.querySelector('#applyModal').classList.add('hidden');
  }
});

load();
loadSources();
