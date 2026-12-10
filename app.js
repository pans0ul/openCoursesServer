'use strict';

// ── 平台配置 ──────────────────────────────────────────────────────────────
const PLATFORMS = [
  {name:'B站公开课',  short:'Bilibili',mark:'B', color:'#fb7299', logo:'/logos/Bilibili-cover.jpg', url:'https://www.bilibili.com/',    desc:'B站公开课与大学课程'},
  {name:'YouTube',    short:'YouTube',mark:'Y', color:'#ff0000', logo:'/logos/youtube-logo-black-background-c0ox70fh7xg5rvli.jpg', url:'https://www.youtube.com/',     desc:'全球公开课与名校讲座'},
  {name:'网易公开课', short:'网易公开课',mark:'网',color:'#d9252b',logo:'/logos/netease-open-courses.png',url:'https://open.163.com/',desc:'名校课程与公开讲座'},
  {name:'中国大学MOOC',short:'中国大学MOOC',mark:'大',color:'#e85b51', url:'https://www.icourse163.org/',  desc:'高校精品在线课程'},
  {name:'学堂在线',   short:'学堂',   mark:'堂',color:'#42a17c', url:'https://www.xuetangx.com/',    desc:'清华发起的慕课平台'},
];

// 统一图标：两端使用同一套内联 SVG，避免系统字体把字符渲染成不同样式。
const ICONS = {
  search:      '<circle cx="11" cy="11" r="7"/><path d="m16.5 16.5 4.5 4.5"/>',
  spark:       '<path d="M12 3v18M3 12h18M5.6 5.6l12.8 12.8M18.4 5.6 5.6 18.4"/>',
  play:        '<path d="M8 5.4v13.2L19 12z" fill="currentColor" stroke="none"/>',
  heart:       '<path d="M20.8 5.6a5.2 5.2 0 0 0-7.4 0L12 7l-1.4-1.4a5.2 5.2 0 1 0-7.4 7.4L12 21l8.8-8a5.2 5.2 0 0 0 0-7.4z"/>',
  heartFilled: '<path d="M20.8 5.6a5.2 5.2 0 0 0-7.4 0L12 7l-1.4-1.4a5.2 5.2 0 1 0-7.4 7.4L12 21l8.8-8a5.2 5.2 0 0 0 0-7.4z" fill="currentColor" stroke="none"/>',
  star:        '<path d="M12 2.8l2.85 5.78 6.38.93-4.62 4.5 1.09 6.35L12 17.36l-5.7 3 1.09-6.35-4.62-4.5 6.38-.93z" fill="currentColor" stroke="none"/>',
  check:       '<path d="M20 6 9 17l-5-5"/>',
  filter:      '<path d="M3 5h18l-7 8v6l-4 2v-8z"/>',
  doc:         '<path d="M7 3h7l4 4v14H7z"/><path d="M10 12h5M10 16h5"/>',
  sparkle:     '<path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z" fill="currentColor" stroke="none"/>',
  arrow:       '<path d="M5 12h14M13 6l6 6-6 6"/>',
};

function icon(name, cls = '') {
  const body = ICONS[name];
  if (!body) return '';
  return `<svg class="icon icon-${name}${cls ? ` ${cls}` : ''}" viewBox="0 0 24 24" width="1em" height="1em" aria-hidden="true" focusable="false" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${body}</svg>`;
}

const EN = {
  '果真首页':'GuozhenServer home','主导航':'Main navigation','发现课程':'Discover courses','字幕搜索':'Subtitle search','课程平台':'Course platforms','关于':'About',
  '申请接入':'API access','登录 / 注册':'Sign in / Register','登录':'Sign in','注册':'Register','登录果真Server':'Sign in to GuozhenServer',
  '真实公开课数据开放平台':'Open Course Data Platform','好课不必到处找':'No more searching everywhere for great courses','一搜就能学。':'Find a course and start learning.',
  '搜索课程或字幕：线性代数、机器学习、梯度下降…':'Search courses or captions: linear algebra, machine learning…','搜索课程或字幕':'Search courses or captions',
  '搜索':'Search','搜课程，也搜视频字幕':'Search courses and video captions','热门：':'Popular:','线性代数':'Linear algebra','机器学习':'Machine learning','心理学':'Psychology','特征向量':'Eigenvectors',
  '从感兴趣的开始':'Browse by subject','全部课程':'All courses','数学与统计':'Mathematics & Statistics','自然科学':'Natural Sciences','计算机与信息':'Computer Science & IT','工程与技术':'Engineering & Technology','农林与食品':'Agriculture & Food','医学与健康':'Medicine & Health','经济与金融':'Economics & Finance','管理与商业':'Management & Business','法律与公共事务':'Law & Public Affairs','社会科学与心理':'Social Sciences & Psychology','人文与历史':'Humanities & History','语言与教育':'Languages & Education','艺术与设计':'Arts & Design','体育与生活':'Sports & Life','跨学科与通识':'Interdisciplinary & General',
  '本周精选':'Editor’s Picks','值得花时间的好课程':'Courses worth your time','来自可信赖的高校与公开课平台，点击即可前往学习。':'From trusted universities and open course platforms. Click to learn on the original site.',
  '推荐':'Featured','最新':'Latest','字幕命中':'Caption matches','筛选':'Filter','还没有找到相关课程':'No courses found','换个关键词试试，或查看全部公开课。':'Try another keyword or browse all courses.','查看全部课程 →':'Browse all courses →','探索更多课程':'Explore more courses',
  '把好奇':'Turn curiosity','变成知识':'into knowledge','真人公开课数据开放平台':'Open Course Data Platform','字幕检索':'Caption search','想找的那句话，':'Find the line you remember,','直接跳到课堂里。':'jump straight to the lesson.','字幕索引收录 B站、YouTube 公开字幕。命中时间戳与原视频时间轴对应，点击直接跳转。':'Search public captions from Bilibili and YouTube. Click a timestamp to jump to the original video.',
  '试试「特征向量」字幕检索':'Try caption search for “eigenvector”','字幕索引':'Caption index','按视频片段建立时间戳索引':'Timestamp index by video segment','已收录':'Indexed','条字幕，点击时间戳跳转':'caption segments. Click a timestamp to jump.','不下载或代理视频':'Videos are not downloaded or proxied','点击时间戳前往原平台 ↗':'Click a timestamp to open the source ↗',
  '合作平台':'Platforms','好内容，来自好平台。':'Great courses come from great platforms.','我们负责发现，你在原站学习。↗':'We help you find courses; learn on the source site. ↗','保持好奇，继续向前。':'Stay curious. Keep learning.','从一门好课开始，发现新的可能。':'Discover new possibilities through a great course.','去发现课程':'Explore courses','课程内容及播放由原平台提供':'Course content and playback are provided by the original platforms',
  '登录后管理 API key、查看使用量和收藏课程。':'Manage API keys, usage, and saved courses after signing in.','昵称':'Display name','邮箱':'Email','密码（至少 8 位）':'Password (at least 8 characters)','退出登录':'Sign out','本月 API 使用量':'API usage this month','创建 API key':'Create API key','API keys':'API keys',
  '来源平台公开课程':'Public course from source platform','字幕尚未接入':'Captions not available','字幕命中：':'Caption match:','条字幕命中':'caption matches','字幕命中见上方。':'Caption matches are shown above.','点击跳转原平台':'Click to open the original platform','没有找到相关课程':'No related courses found','暂无课程':'No courses yet','换个关键词试试。':'Try a different keyword.','先运行同步命令获取课程。':'Run the catalog sync to add courses.','字幕命中：':'Caption matches','选择上方分类即可筛选课程':'Choose a subject above to filter courses','运行同步命令后会自动更新课程列表':'The course list updates after syncing the catalog','正在查询课程索引…':'Searching the course catalog…','索引服务暂不可用':'Catalog service is unavailable','课程索引服务未连接':'Course catalog is not connected','请先运行 python3 scripts/ingest_bilibili.py 同步课程，再启动 python3 scripts/server.py。':'Sync courses, then start the server.',
  '登录':'Sign in','收藏':'Save course','前往课程':'Open course','已接入':'Connected','待平台授权':'Awaiting platform authorization','来源平台':'Source platform','申请接入果真Server':'Request API access to GuozhenServer','接入公开课索引，获取 API 访问权限':'Access the open course catalog API','个人开发者':'Individual','企业 / 机构':'Company / Institution','姓名 / 机构名称 *':'Name / Organization *','联系邮箱 *':'Contact email *','平台名称（如有）':'Platform name (optional)','你的名字或机构名':'Your name or organization','你的平台或产品名称':'Your platform or product name','平台或机构名称':'Your platform or organization','简要描述你希望如何使用本 API':'Briefly describe how you plan to use this API','API 接入端点（如有）':'API endpoint (optional)','用途描述':'Intended use','选择套餐':'Choose a plan','提交申请':'Submit request','申请已提交！':'Request submitted!','我们将在 1-3 个工作日内审核并通过邮件回复。':'We will review your request and reply by email within 1–3 business days.','申请编号':'Request ID','姓名和邮箱为必填项':'Name and email are required','提交失败':'Submission failed','网络错误，请稍后重试':'Network error. Please try again.','网络错误，请稍后重试。':'Network error. Please try again.','正在思考…':'Thinking…','果真助手':'Guozhen Assistant','你好！我是果真 AI 助手，可以帮你推荐课程、解答学习问题。试试问我：「推荐入门机器学习的课程」':'Hi! I’m the Guozhen assistant. Ask me to recommend courses or help with your studies.','发送':'Send','问我任何关于公开课的问题…':'Ask me anything about open courses…','打开菜单':'Open menu','搜索课程或字幕：线性代数、机器学习、梯度下降…':'Search courses or captions: linear algebra, machine learning…','关键方程 ax=λx，x 是特征向量':'The key equation is ax=λx, where x is an eigenvector','首先要找到特征值，找到特征向量':'First find the eigenvalues and eigenvectors','真实公开课数据开放平台 · 课程内容及播放由原平台提供':'Open Course Data Platform · Course content and playback are provided by the original platforms','，':',',
  '搜索方式':'Search mode','搜索课程':'Search courses','问 Agent':'Ask Agent','提问':'Ask','问我任何关于公开课的问题：推荐入门机器学习的课程…':'Ask anything about open courses, e.g. “recommend a beginner machine learning course”','Agent 回答会引用站内课程与字幕':'Answers cite courses and captions from this site','Agent 回答':'Agent answer','问题：':'Question: ','相关课程':'Related courses','字幕里的相关内容':'Relevant captions','回答基于站内课程索引与字幕生成，内容仅供参考。':'Answers are generated from this site’s course index and captions, for reference only.','改用搜索查看课程 →':'Browse matching courses →','正在检索站内课程…':'Searching this site’s courses…','Agent 服务暂不可用':'Agent service is unavailable',
  // 品牌、页脚与无障碍标签
  '果真Server':'GuozhenServer','果真Server logo':'GuozhenServer logo','© 2026 果真Server':'© 2026 GuozhenServer','关闭':'Close','移动端导航':'Mobile navigation',
  '课程分类':'Course categories','更多':'More','AI 课程助手':'AI course assistant','打开课程助手':'Open course assistant','关闭菜单':'Close menu',
  '服务条款':'Terms of Service','隐私政策':'Privacy Policy',
  '真实公开课数据开放平台 · 课程内容及播放由原平台提供 ·':'Open Course Data Platform · Course content and playback are provided by the original platforms ·',
  // 申请接入弹窗
  '获取公开课索引 API，接入 116 门课程、42 万条字幕数据':'Access the open course catalog API with 116 courses and 420,000 caption segments',
  '姓名 / 机构名称':'Name / Organization','联系邮箱':'Contact email','产品 / 平台名称':'Platform name','可选':'Optional',
  '用途描述':'Intended use','简要描述你希望如何使用本 API，有助于加快审核':'Briefly describe how you plan to use this API to speed up review',
  '我已阅读并同意':'I have read and agree to the ','，数据仅用于课程索引目的':', and the data will be used only for course indexing.',
  '通常在 1–3 个工作日内邮件回复 · 免费套餐无需等待审核':'Usually reviewed by email within 1–3 business days · Free plans need no review',
  '申请已提交':'Request submitted','我们将在 1–3 个工作日内审核并通过邮件回复。':'We will review your request and reply by email within 1–3 business days.',
  '好的，知道了':'Got it',
  // 首页 API 接入卡片
  '一次接入，三种开放形式':'One integration, three open formats',
  '同一套账号、额度与字段规范，按你的工程习惯任选或混用。':'One account, quota, and field schema — choose the format that fits your stack, or mix them.',
  '服务端标准集成':'Standard server-side integration',
  '已有后端服务时最直接的方式，返回结构化 JSON，字段可按需指定。':'The most direct option if you already run a backend: return structured JSON with the fields you need.',
  '适合 自建服务端 · 网页与小程序':'Best for custom backends · web and mini apps',
  '大模型与 Agent 直挂':'Plug into LLMs and agents',
  '挂载为 MCP Server，模型直接把全部能力当工具调用，无需自行封装。':'Mount it as an MCP server so models can call every capability as a tool without custom wrappers.',
  '适合 大模型应用 · Agent 框架':'Best for LLM apps · agent frameworks',
  '智能体之间互调':'Agent-to-agent calls',
  '封装为标准 Skill，供智能体之间按任务直接调用。':'Expose it as a standard skill so agents can call it directly per task.',
  '适合 多智能体系统 · 系统级助手':'Best for multi-agent systems · system assistants'
};
let language = localStorage.getItem('guozhen-language') || 'zh';
const tx = (zh, en) => language === 'en' ? (en || EN[zh] || zh) : zh;
const originalTexts = new WeakMap();
const originalAttributes = new WeakMap();
function applyLanguage() {
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const node = walker.currentNode;
    if (node.parentElement?.closest('#courseGrid,#subtitleHits,#agentAnswer,.msg')) continue;
    if (!originalTexts.has(node)) originalTexts.set(node, node.nodeValue);
    const original = originalTexts.get(node);
    const trimmed = original.trim();
    if (!trimmed) continue;
    const translated = language === 'en' ? (EN[trimmed] || trimmed) : trimmed;
    node.nodeValue = original.replace(trimmed, translated);
  }
  document.querySelectorAll('[placeholder],[aria-label],[title],[alt]').forEach(el => {
    if (!originalAttributes.has(el)) originalAttributes.set(el, {});
    const originals = originalAttributes.get(el);
    for (const attr of ['placeholder','aria-label','title','alt']) {
      if (!el.hasAttribute(attr)) continue;
      originals[attr] ??= el.getAttribute(attr);
      const original = originals[attr];
      el.setAttribute(attr, language === 'en' ? (EN[original] || original) : original);
    }
  });
  document.documentElement.lang = language === 'en' ? 'en' : 'zh-CN';
  document.title = language === 'en' ? 'GuozhenServer Open Course Data Platform' : '果真Server 真实公开课数据开放平台';
  document.querySelector('#langBtn').textContent = language === 'en' ? '中文' : 'EN';
  document.querySelector('#agentGreeting').textContent = tx('你好！我是果真课程助手，只解答公开课相关问题，比如课程推荐、内容难度和学习路径。试试问我：「推荐入门机器学习的课程」','Hi! I’m the Guozhen course assistant. I only answer questions about open courses — recommendations, difficulty, and learning paths. Try: “recommend a beginner machine learning course”.');
  const favicon = document.querySelector('#faviconLink');
  if (favicon) favicon.href = language === 'en' ? '/logos/favicon-en.svg?v=20261129' : '/logos/favicon-zh.svg?v=20261129';
  moveNavIndicator();
}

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

// 封面等外部图片统一走 HTTPS：B站封面给的是 http://，HTTPS 页面上会变成混合内容。
const httpsUrl = url => String(url||'').replace(/^http:\/\//i, 'https://');

const platformFor = name => PLATFORMS.find(p=>p.name===name) || PLATFORMS[0];
const displayPlatform = name => language === 'en' ? ({'B站公开课':'Bilibili','中国大学MOOC':'China University MOOC','学堂在线':'XuetangX','网易公开课':'NetEase Open Course'}[name] || name) : name;
const displayTag = tag => language === 'en' ? ({'国学':'Chinese classics','儒家经典':'Confucian classics','佛学':'Buddhist studies','佛家典籍':'Buddhist scriptures','道家思想':'Daoist philosophy','道家经典':'Daoist classics','中国哲学':'Chinese philosophy'}[tag] || tag) : tag;

function courseTags(raw) {
  if (Array.isArray(raw)) return raw;
  if (!raw) return [];
  try {
    const parsed = JSON.parse(raw);
    if (Array.isArray(parsed)) return parsed;
  } catch (_) {}
  return String(raw).split(/[，,;；]/).map(x=>x.trim()).filter(Boolean);
}

function ratingMeta(course) {
  if (course.rating_value == null || course.rating_scale == null)
    return `<p class="rating-meta rating-unavailable">${tx('暂无评分','No ratings yet')}</p>`;
  const score = Number(course.rating_value);
  const scale = Number(course.rating_scale);
  if (!Number.isFinite(score) || !Number.isFinite(scale) || scale <= 0) return '';
  const count = Number(course.rating_count || 0);
  const details = [course.rating_source, course.rating_checked_at ? `${tx('核查于','Checked on')} ${course.rating_checked_at.slice(0, 10)}` : ''].filter(Boolean).join(' · ');
  return `<p class="rating-meta"${details ? ` title="${esc(details)}"` : ''}>${icon('star')} ${score.toFixed(1)} / ${scale}${count > 0 ? ` · ${count.toLocaleString()} ${tx('条评价','ratings')}` : ''}${course.rating_source ? ` · ${esc(tx(course.rating_source, 'User ratings'))}` : ''}</p>`;
}

function ratingControls(course) {
  if (!currentUser) {
    return `<p class="rating-login"><a href="/account">${tx('登录后可评分','Sign in to rate this course')}</a></p>`;
  }
  const mine = Number(course.my_rating || 0);
  const stars = [1, 2, 3, 4, 5].map(value =>
    `<button class="rate-star${value <= mine ? ' on' : ''}" type="button"
       data-rate="${value}" data-course="${esc(course.id)}"
       aria-label="${tx('评','Rate')} ${value} ${tx('星','stars')}" title="${value} / 5">${icon('star')}</button>`).join('');
  return `<div class="rate-row"><span>${tx('我的评分','My rating')}</span>${stars}</div>`;
}

function courseMetrics(course) {
  const labels = [
    ['view_count', '播放', 'views'],
    ['like_count', '点赞', 'likes'],
    ['comment_count', '评论', 'comments'],
  ];
  const parts = labels.filter(([key]) => course[key] != null)
    .map(([key, zh, en]) => `${Number(course[key]).toLocaleString()} ${tx(zh, en)}`);
  if (!parts.length) return '';
  const checked = course.metrics_checked_at
    ? `${tx('统计更新于','Stats updated')} ${course.metrics_checked_at.slice(0, 10)}` : '';
  return `<p class="course-metrics">${parts.join(' · ')}${checked ? ` <small>${esc(checked)}</small>` : ''}</p>`;
}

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
  const fallback = `<div class="cover-fallback" style="background:${p.color}">${p.logo ? `<img class="cover-platform-logo" src="${p.logo}" alt="${esc(displayPlatform(course.platform))}" onerror="this.remove()">` : p.mark}</div>`;
  if (course.cover_url) {
    return `<img src="${esc(httpsUrl(course.cover_url))}" alt="${esc(course.title)}"
              referrerpolicy="no-referrer"
              onerror="this.style.display='none';this.nextElementSibling.style.display='flex'"
              class="${cls}" loading="lazy">
            <div class="cover-fallback" style="display:none;background:${p.color}">${p.logo ? `<img class="cover-platform-logo" src="${p.logo}" alt="${esc(displayPlatform(course.platform))}" onerror="this.remove()">` : p.mark}</div>`;
  }
  return fallback;
}

// ── 状态 ──────────────────────────────────────────────────────────────────
let query = '', category = '全部', sort = '推荐';
let searchMode = localStorage.getItem('guozhen-search-mode') === 'agent' ? 'agent' : 'search';
let saved = new Set();
try { saved = new Set(JSON.parse(localStorage.getItem('guozhen-saved-courses') || '[]')); } catch (_) {}
let courses = [], sources = [], subtitleHits = [];
let currentUser = null;
let applyType = 'personal', selectedPlan = 'personal_free';
localStorage.removeItem('guozhen-session');

// ── DOM refs ──────────────────────────────────────────────────────────────
const grid        = document.querySelector('#courseGrid');
const titleEl     = document.querySelector('#resultsTitle');
const descEl      = document.querySelector('#resultsDesc');
const summaryEl   = document.querySelector('#searchSummary');
const emptyEl     = document.querySelector('#emptyState');
const kickerEl    = document.querySelector('#resultKicker');
const subHitsEl   = document.querySelector('#subtitleHits');
const searchFormEl= document.querySelector('#searchForm');
const searchInputEl = document.querySelector('#searchInput');
const searchSubmitEl = document.querySelector('#searchSubmit');
const searchHintEl = document.querySelector('#searchHint');
const agentAnswerEl = document.querySelector('#agentAnswer');

// ── 字幕命中区 ────────────────────────────────────────────────────────────
function renderSubtitleHits(hits) {
  if (!hits || hits.length === 0) { subHitsEl.hidden = true; return; }
  subHitsEl.hidden = false;
  subHitsEl.innerHTML = `
    <div class="section-heading" style="margin-bottom:14px">
      <div>
        <div class="section-kicker">SUBTITLE SEARCH <span>·</span> ${tx('字幕命中','Caption matches')}</div>
        <h2 style="font-size:1.25rem;margin:4px 0">${language === 'en' ? `Found ${hits.length} matches in video captions` : `在视频字幕里找到 ${hits.length} 处匹配`}</h2>
        <p style="color:var(--text-2);font-size:.88rem;margin:0">${tx('点击时间戳直接跳到视频对应进度','Click a timestamp to jump to that point in the video.')}</p>
      </div>
    </div>
    <div style="display:flex;flex-direction:column;gap:8px">
      ${hits.map(h => {
        const secs = Math.floor((h.start_ms||0)/1000);
        const p    = platformFor(h.platform);
        const videoUrl = h.video_url || h.course_url;
        const link = buildTimestampUrl(videoUrl, h.platform, secs);
        const can  = supportsDeeplink(h.platform);
        return `<div class="sub-hit">
          ${h.cover_url ? `<img src="${esc(httpsUrl(h.cover_url))}" referrerpolicy="no-referrer" class="sub-cover" loading="lazy" onerror="this.style.display='none'">` : ''}
          <a class="sub-ts" href="${esc(link)}" target="_blank" rel="noopener"
             onclick="toast('${can ? (language === 'en' ? 'Jump to ' : '跳转到 ')+h.time : (language === 'en' ? 'Go to ' : '请手动定位到 ')+h.time}')">
            ${icon('play')} ${esc(h.time)}
          </a>
          <div class="sub-body">
            <p class="sub-text">${esc(h.text)}</p>
            <p class="sub-meta">
              <span class="sub-ptag" style="background:${p.color}22;color:${p.color}">${esc(displayPlatform(h.platform))}</span>
              ${h.transcript_type === 'asr' ? `<span class="transcript-badge" title="${esc(h.transcript_model || '')}">${tx('AI 转写','AI transcript')}</span>` : ''}
              ${esc(h.course_title)}${h.part_title ? ` · ${esc(h.part_title)}` : ''}
            </p>
          </div>
          <a class="sub-jump" href="${esc(videoUrl)}" target="_blank" rel="noopener" title="${tx('前往课程','Open course')}">↗</a>
        </div>`;
      }).join('')}
    </div>`;
}

// ── 主搜索 ────────────────────────────────────────────────────────────────
async function load() {
  grid.innerHTML = `<div class="loading-state">${tx('正在查询课程索引…','Searching the course catalog…')}</div>`;
  subHitsEl.hidden = true;

  try {
    const params = new URLSearchParams({q: query, category: category === '全部' ? '' : category});
    const [courseData, subData] = await Promise.all([
      fetch(`/api/search?${params}`).then(r => { if (!r.ok) throw Error(tx('索引服务暂不可用','Catalog service is unavailable')); return r.json(); }),
      query
        ? fetch(`/api/search_subtitles?${new URLSearchParams({q: query, limit: 30})}`).then(r=>r.json()).catch(()=>({results:[]}))
        : Promise.resolve({results:[]}),
    ]);
    courses = courseData.results || [];
    subtitleHits = subData.results || [];
    renderSubtitleHits(subtitleHits);
    render();
  } catch(e) {
    courses = [];
    grid.hidden = true;
    emptyEl.hidden = false;
    emptyEl.querySelector('h3').textContent = tx('课程索引服务未连接','Course catalog is not connected');
    emptyEl.querySelector('p').textContent = tx('请先运行 python3 scripts/ingest_bilibili.py 同步课程，再启动 python3 scripts/server.py。','Sync courses, then start the server.');
    toast(e.message);
  }
}

function render() {
  let found = [...courses];
  if (sort === '最新') found.reverse();
  if (sort === '字幕命中') found.sort((a,b) => (b.hits||[]).length - (a.hits||[]).length);

  if (query) {
    titleEl.textContent = language === 'en' ? `Courses related to “${query}”` : `"${query}" 相关课程`;
    descEl.textContent  = tx('搜索课程标题；字幕命中见上方。','Search course titles; caption matches are shown above.');
    kickerEl.innerHTML  = `SEARCH RESULTS <span>·</span> ${tx('搜索结果','Search results')}`;
    summaryEl.hidden    = false;
    summaryEl.innerHTML = language === 'en' ? `<strong>${found.length}</strong> courses found · caption matches above · open on the source platform` : `找到 <strong>${found.length}</strong> 门相关课程 · 字幕命中见上方 · 点击跳转原平台`;
  } else {
    titleEl.textContent = category === '全部' ? tx('值得花时间的好课程','Courses worth your time') : `${esc(language === 'en' ? (EN[category] || category) : category)} · ${tx('课程索引','Course catalog')}`;
    descEl.textContent  = tx('来自可信赖的高校与公开课平台，点击即可前往学习。','From trusted universities and open course platforms. Click to learn on the original site.');
    kickerEl.innerHTML  = `OPEN CATALOG <span>·</span> ${tx('实时索引','Live index')}`;
    summaryEl.hidden    = true;
  }

  grid.innerHTML = found.map((c, i) => {
    const p    = platformFor(c.platform);
    const hit  = (c.hits||[])[0];
    const secs = hit ? hit[0].split(':').reduce((n,x)=>n*60+Number(x),0) : 0;
    return `<article class="course-card">
      <a href="${esc(c.url)}" target="_blank" rel="noopener" aria-label="${language === 'en' ? 'Open ' : '前往'}${esc(displayPlatform(c.platform))}: ${esc(c.title)}">
        <div class="course-cover">
          ${coverHtml(c)}
          <span class="cover-play">${icon('play')}</span>
        </div>
      </a>
      <div class="course-body">
        <div class="course-tags">
          <span class="platform-tag" style="background:${p.color}22;color:${p.color}">${esc(displayPlatform(c.platform))}</span>
          <span class="subject-tag">${esc(language === 'en' ? (EN[c.category] || c.category || EN['跨学科与通识']) : (c.category||'跨学科与通识'))}</span>
          ${c.subcategory && c.subcategory !== '其他/待分类' ? `<span class="subject-tag">${esc(language === 'en' ? (EN[c.subcategory] || c.subcategory) : c.subcategory)}</span>` : ''}
          ${c.course_type && c.course_type !== '课程' ? `<span class="subject-tag">${esc(language === 'en' ? ({'讲座':'Lecture','系列讲座':'Lecture series'}[c.course_type] || c.course_type) : c.course_type)}</span>` : ''}
          ${courseTags(c.tags).map(tag=>`<span class="subject-tag">${esc(displayTag(tag))}</span>`).join('')}
        </div>
        <h3>${esc(c.title)}</h3>
        <p class="teacher">${esc([c.teacher,c.institution].filter(Boolean).join(' · ')||tx('来源平台公开课程','Public course from source platform'))}</p>
        ${ratingMeta(c)}
        ${ratingControls(c)}
        ${courseMetrics(c)}
        ${hit ? `<p class="teacher subtitle-excerpt">${tx('字幕命中：','Caption match: ')}${esc(hit[1])}${hit[2] === 'asr' ? ` <span class="transcript-badge" title="${esc(hit[3] || '')}">${tx('AI 转写','AI transcript')}</span>` : ''}</p>` : ''}
        <div class="card-bottom">
          <span class="subtitle-count"><span>${icon('doc')}</span>${Number(c.subtitle_segment_count||0) > 0 ? `${Number(c.subtitle_segment_count).toLocaleString()} ${tx('条字幕','captions')}${Number(c.asr_segment_count||0) > 0 ? ` · ${Number(c.asr_segment_count).toLocaleString()} ${tx('条 AI 转写','AI transcripts')}` : ''}` : tx('尚无已收录字幕','No captions indexed yet')}</span>
          <div class="card-actions">
            ${hit ? `<button class="timestamp-button"
              data-url="${esc(c.url)}" data-platform="${esc(c.platform)}"
              data-time="${esc(hit[0])}" data-seconds="${secs}">${icon('play')} ${esc(hit[0])}</button>` : ''}
            <button class="save-button${saved.has(c.title) ? ' saved' : ''}" data-save="${esc(c.title)}" aria-label="${tx('收藏','Save course')}">
              ${icon(saved.has(c.title) ? 'heartFilled' : 'heart')}
            </button>
          </div>
        </div>
      </div>
    </article>`;
  }).join('');

  grid.hidden  = found.length === 0;
  emptyEl.hidden = found.length > 0;
  if (found.length === 0) {
    emptyEl.querySelector('h3').textContent = query ? tx('没有找到相关课程','No related courses found') : tx('暂无课程','No courses yet');
    emptyEl.querySelector('p').textContent  = query ? tx('换个关键词试试。','Try a different keyword.') : tx('先运行同步命令获取课程。','Run the catalog sync to add courses.');
  }
  document.querySelector('#loadMore').parentElement.hidden = !!query || category !== '全部';

  grid.querySelectorAll('.rate-star').forEach(button => button.addEventListener('click', async () => {
    const courseId = button.dataset.course;
    const value = Number(button.dataset.rate);
    try {
      const response = await fetch(`/api/courses/${encodeURIComponent(courseId)}/rating`, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({value}),
      });
      const data = await response.json();
      if (!response.ok) { toast(data.error || tx('评分失败，请稍后再试','Rating failed, please try again')); return; }
      const course = courses.find(item => item.id === courseId);
      if (course) {
        course.my_rating = value;
        course.rating_value = data.rating.value;
        course.rating_scale = data.rating.scale;
        course.rating_count = data.rating.count;
        course.rating_source = data.rating.source;
      }
      const card = button.closest('.course-card');
      card.querySelectorAll('.rate-star').forEach(star =>
        star.classList.toggle('on', Number(star.dataset.rate) <= value));
      const meta = card.querySelector('.rating-meta');
      if (meta && course) meta.outerHTML = ratingMeta(course);
      toast(tx('评分已保存','Rating saved'));
    } catch (_) {
      toast(tx('网络错误，请稍后重试','Network error. Please try again.'));
    }
  }));

  grid.querySelectorAll('.timestamp-button').forEach(b => b.addEventListener('click', () => {
    const {time, seconds, platform, url} = b.dataset;
    const link = buildTimestampUrl(url, platform, Number(seconds));
    toast(supportsDeeplink(platform) ? (language === 'en' ? `Jump to ${time}` : `跳转到 ${time}`) : (language === 'en' ? `Go to ${time} manually` : `请手动定位到 ${time}`));
    window.open(link, '_blank', 'noopener');
  }));
  grid.querySelectorAll('.save-button').forEach(b => b.addEventListener('click', () => {
    const n = b.dataset.save;
    saved.has(n) ? saved.delete(n) : saved.add(n);
    localStorage.setItem('guozhen-saved-courses', JSON.stringify([...saved]));
    render();
  }));
}

// ── 平台列表 ──────────────────────────────────────────────────────────────
function renderSources() {
  document.querySelector('#platformList').innerHTML = PLATFORMS.map(p => {
    const src  = sources.find(s => s.label === p.name);
    const live = src?.status === 'live';
    return `<a class="platform-card" href="${p.url}" target="_blank" rel="noopener">
      ${p.logo ? `<img class="platform-logo-image" src="${p.logo}" alt="${esc(displayPlatform(p.name))} logo" loading="lazy">` : `<span class="platform-logo" style="background:${p.color}">${p.mark}</span>`}
      <span>
        <strong>${esc(displayPlatform(p.name))}</strong>
        <small>${live ? tx('已接入','Connected') : src?.status === 'authorization_required' ? tx('待平台授权','Awaiting platform authorization') : (language === 'en' ? ({'B站公开课与大学课程':'Bilibili courses and university lectures','全球公开课与名校讲座':'Open courses and university lectures worldwide','名校课程与公开讲座':'Courses and public lectures from top universities','高校精品在线课程':'University online courses','清华发起的慕课平台':'MOOC platform founded by Tsinghua'}[p.desc] || p.desc) : p.desc)}</small>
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
const PLAN_EN_LABELS = {'个人免费版':'Individual Free','企业免费版':'Business Free','企业专业版':'Business Pro','企业旗舰版':'Business Enterprise'};

function renderPlans(type) {
  const container = document.querySelector('#applyPlans');
  const plans = Object.entries(PLAN_LABELS).filter(([,v]) => type === 'personal' ? v.type === 'personal' : v.type === 'enterprise');
  if (type === 'personal') selectedPlan = 'personal_free';
  else selectedPlan = 'enterprise_free';
  container.innerHTML = plans.map(([key, v]) => {
    const label = language === 'en' ? (PLAN_EN_LABELS[v.label] || v.label) : v.label;
    const quota = language === 'en' ? v.quota.replace(' 次/月',' calls/month').replace('无限制','Unlimited') : v.quota;
    const isFree = v.price === '免费';
    const price  = language === 'en' && isFree ? 'Free' : v.price;
    const badge  = isFree ? `<span class="plan-free-badge">${language === 'en' ? 'Free' : '免费'}</span>` : '';
    return `<div class="plan-card ${key === selectedPlan ? 'active' : ''}" data-plan="${key}" onclick="selectPlan('${key}')">
      <h4>${label}${badge}</h4>
      <div class="plan-quota">${quota}</div>
      <div class="plan-price">${isFree ? (language === 'en' ? 'Free' : '免费') : price}</div>
    </div>`;
  }).join('');
}
window.selectPlan = key => {
  selectedPlan = key;
  document.querySelectorAll('.plan-card').forEach(c => c.classList.toggle('active', c.dataset.plan === key));
};

function resetApplyModal() {
  document.querySelector('#applyForm').style.display = '';
  document.querySelector('#applySuccess').classList.add('hidden');
  document.querySelector('#applyName').value = '';
  document.querySelector('#applyContact').value = '';
  document.querySelector('#applyPlatform').value = '';
  document.querySelector('#applyDesc').value = '';
  document.querySelector('#applyAgree').checked = false;
  ['#applyName','#applyContact'].forEach(sel => document.querySelector(sel).classList.remove('has-error'));
  ['#applyNameErr','#applyContactErr','#applyAgreeErr'].forEach(sel => { document.querySelector(sel).textContent = ''; });
  document.querySelectorAll('.apply-tab').forEach(x => x.classList.toggle('active', x.dataset.type === 'personal'));
  applyType = 'personal';
  renderPlans('personal');
}

function closeApplyModal() {
  document.querySelector('#applyModal').classList.add('hidden');
}

function openApplyModal() {
  document.querySelector('#applyModal').classList.remove('hidden');
  resetApplyModal();
}

document.querySelector('#applyBtn').addEventListener('click', openApplyModal);
document.querySelector('#apiApplyBtn').addEventListener('click', openApplyModal);
document.querySelector('#applyClose').addEventListener('click', closeApplyModal);
document.querySelector('#applySuccessClose').addEventListener('click', closeApplyModal);
document.querySelector('#applyModal').addEventListener('click', e => {
  if (e.target === document.querySelector('#applyModal')) closeApplyModal();
});
document.querySelectorAll('.apply-tab').forEach(t => t.addEventListener('click', () => {
  document.querySelectorAll('.apply-tab').forEach(x => x.classList.remove('active'));
  t.classList.add('active');
  applyType = t.dataset.type;
  renderPlans(applyType);
}));

// 实时清除错误状态
document.querySelector('#applyName').addEventListener('input', () => {
  document.querySelector('#applyName').classList.remove('has-error');
  document.querySelector('#applyNameErr').textContent = '';
});
document.querySelector('#applyContact').addEventListener('input', () => {
  document.querySelector('#applyContact').classList.remove('has-error');
  document.querySelector('#applyContactErr').textContent = '';
});

document.querySelector('#applySubmit').addEventListener('click', async () => {
  const name    = document.querySelector('#applyName').value.trim();
  const contact = document.querySelector('#applyContact').value.trim();
  const agreed  = document.querySelector('#applyAgree').checked;
  let valid = true;

  if (!name) {
    document.querySelector('#applyName').classList.add('has-error');
    document.querySelector('#applyNameErr').textContent = language === 'en' ? 'Name is required' : '请填写姓名';
    valid = false;
  }
  if (!contact || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(contact)) {
    document.querySelector('#applyContact').classList.add('has-error');
    document.querySelector('#applyContactErr').textContent = language === 'en' ? 'Enter a valid email' : '请填写有效邮箱';
    valid = false;
  }
  if (!agreed) {
    document.querySelector('#applyAgreeErr').textContent = language === 'en' ? 'Please agree to the terms' : '请勾选同意服务条款';
    valid = false;
  }
  if (!valid) return;

  const btn = document.querySelector('#applySubmit');
  btn.disabled = true;
  btn.textContent = language === 'en' ? 'Submitting…' : '提交中…';

  const body = {
    type:         applyType,
    name,
    contact,
    platform:     document.querySelector('#applyPlatform').value.trim(),
    api_endpoint: '',
    description:  document.querySelector('#applyDesc').value.trim(),
    plan:         selectedPlan,
  };
  try {
    const res = await fetch('/api/apply', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(body)});
    const data = await res.json();
    btn.disabled = false;
    btn.textContent = language === 'en' ? 'Submit request' : '提交申请';
    if (!res.ok) { toast(data.error || (language === 'en' ? 'Submission failed' : '提交失败')); return; }
    document.querySelector('#applyForm').style.display = 'none';
    const planInfo = PLAN_LABELS[selectedPlan] || {};
    const planLabel = language === 'en' ? (PLAN_EN_LABELS[planInfo.label] || planInfo.label || '') : (planInfo.label || '');
    document.querySelector('#applySuccessMsg').textContent = language === 'en'
      ? 'We will review your request and reply by email within 1–3 business days.'
      : '我们将在 1–3 个工作日内审核并通过邮件回复。';
    const mailStatus = data.email && data.email.applicant_sent
      ? tx('确认邮件已发送至该邮箱', 'Confirmation email sent')
      : data.email && data.email.configured
        ? tx('审核结果将通过该邮箱通知', 'Review result will be sent to this email')
        : tx('未配置邮件服务，请联系管理员查看进度', 'Email service is not configured');
    document.querySelector('#applySuccessMeta').innerHTML = `
      <strong>${language === 'en' ? 'Request ID' : '申请编号'}</strong>：#${data.app_id}<br>
      <strong>${language === 'en' ? 'Plan' : '套餐'}</strong>：${planLabel}<br>
      <strong>${language === 'en' ? 'Contact' : '联系邮箱'}</strong>：${esc(contact)}<br>
      <strong>${language === 'en' ? 'Email' : '邮件通知'}</strong>：${esc(mailStatus)}
    `;
    document.querySelector('#applySuccess').classList.remove('hidden');
  } catch(e) {
    btn.disabled = false;
    btn.textContent = language === 'en' ? 'Submit request' : '提交申请';
    toast(language === 'en' ? 'Network error. Please try again.' : '网络错误，请稍后重试');
  }
});


// ── Agent 对话 ────────────────────────────────────────────────────────────
const agentBtn   = document.querySelector('#agentBtn');
const agentPanel = document.querySelector('#agentPanel');
const agentMsgs  = document.querySelector('#agentMsgs');
const agentInput = document.querySelector('#agentInput');
let agentConversationId = '';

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
  const typing = addMsg(tx('正在思考…','Thinking…'), 'bot typing');
  try {
    const res = await fetch('/api/agent', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({message: msg, conversation_id: agentConversationId}),
    });
    const data = await res.json();
    typing.remove();
    if (data.error) { addMsg(tx('抱歉，','Sorry, ') + data.error); return; }
    if (data.conversation_id) agentConversationId = data.conversation_id;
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
          ${c.cover_url ? `<img src="${esc(httpsUrl(c.cover_url))}" referrerpolicy="no-referrer" style="width:40px;height:28px;object-fit:cover;border-radius:4px;flex-shrink:0" loading="lazy" onerror="this.style.display='none'">` : `<span style="width:28px;height:28px;border-radius:4px;background:${p.color};color:#fff;display:flex;align-items:center;justify-content:center;font-weight:700;font-size:.75rem;flex-shrink:0">${p.mark}</span>`}
          <span style="flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(c.title)}</span>
          <span style="color:${p.color};font-size:.7rem;flex-shrink:0">${esc(c.platform)}</span>
        </a>`;
      }).join('');
      agentMsgs.appendChild(ref);
      agentMsgs.scrollTop = agentMsgs.scrollHeight;
    }
  } catch(e) {
    typing.remove();
    addMsg(tx('网络错误，请稍后重试。','Network error. Please try again.'));
  }
}

document.querySelector('#agentSend').addEventListener('click', sendAgentMessage);
agentInput.addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); sendAgentMessage(); } });

// ── 搜索框模式：搜索 / Agent 问答 ─────────────────────────────────────────
const SEARCH_MODE_COPY = {
  search: {
    placeholder: '搜索课程或字幕：线性代数、机器学习、梯度下降…',
    submit: '搜索',
    hint: '搜课程，也搜视频字幕',
    icon: 'arrow',
  },
  agent: {
    placeholder: '问我任何关于公开课的问题：推荐入门机器学习的课程…',
    submit: '提问',
    hint: 'Agent 回答会引用站内课程与字幕',
    icon: 'spark',
  },
};
let lastAgentAnswer = null, lastAgentQuestion = '';
let homeAgentConversationId = '';

function setSearchMode(mode) {
  searchMode = mode === 'agent' ? 'agent' : 'search';
  localStorage.setItem('guozhen-search-mode', searchMode);
  document.querySelectorAll('.search-mode-btn').forEach(btn => {
    const active = btn.dataset.mode === searchMode;
    btn.classList.toggle('active', active);
    btn.setAttribute('aria-selected', active ? 'true' : 'false');
  });
  const copy = SEARCH_MODE_COPY[searchMode];
  searchInputEl.placeholder = tx(copy.placeholder);
  searchInputEl.setAttribute('aria-label', tx(copy.placeholder));
  searchSubmitEl.innerHTML = `${esc(tx(copy.submit))} <span>${icon(copy.icon)}</span>`;
  searchHintEl.innerHTML = `<i class="live-dot"></i> ${esc(tx(copy.hint))}`;
}

function formatAgentText(text) {
  return esc(text)
    .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
    .replace(/`([^`]+)`/g, '<code>$1</code>')
    .replace(/\n/g, '<br>');
}

function agentRefsHtml(courses, subtitles) {
  const courseItems = (courses || []).map(c => {
    const p = platformFor(c.platform);
    const meta = [displayPlatform(c.platform), c.category].filter(Boolean).map(esc).join(' · ');
    return `<a class="agent-ref" href="${esc(c.url)}" target="_blank" rel="noopener">
      ${c.cover_url
        ? `<img src="${esc(httpsUrl(c.cover_url))}" referrerpolicy="no-referrer" alt="" loading="lazy" onerror="this.style.display='none'">`
        : `<span class="agent-ref-mark" style="background:${p.color}">${esc(p.mark)}</span>`}
      <span class="agent-ref-body"><strong>${esc(c.title)}</strong><small>${meta}</small></span>
      <span class="agent-ref-arrow">↗</span>
    </a>`;
  }).join('');

  const subItems = (subtitles || []).map(s => {
    const secs = String(s.time || '0:00:00').split(':').reduce((n, x) => n * 60 + Number(x), 0);
    const link = buildTimestampUrl(s.video_url || s.course_url || '', s.platform || '', secs);
    const badge = s.transcript_type === 'asr'
      ? ` · <span class="transcript-badge">${tx('AI 转写','AI transcript')}</span>` : '';
    return `<a class="agent-ref agent-ref-sub" href="${esc(link)}" target="_blank" rel="noopener">
      <span class="agent-ref-time">${icon('play')} ${esc(s.time)}</span>
      <span class="agent-ref-body"><strong>${esc(s.text)}</strong><small>${esc(s.course_title)}${s.part_title ? ' · ' + esc(s.part_title) : ''}${badge}</small></span>
    </a>`;
  }).join('');

  if (!courseItems && !subItems) return '';
  return `<div class="agent-refs">
    ${courseItems ? `<div class="agent-refs-col"><h4>${esc(tx('相关课程'))}</h4>${courseItems}</div>` : ''}
    ${subItems ? `<div class="agent-refs-col"><h4>${esc(tx('字幕里的相关内容'))}</h4>${subItems}</div>` : ''}
  </div>`;
}

function renderAgentAnswer(data, question) {
  lastAgentAnswer = data;
  lastAgentQuestion = question;
  agentAnswerEl.hidden = false;
  const provider = data.provider && data.provider !== 'restricted'
    ? `<span class="agent-answer-provider">${esc(data.provider)}</span>` : '';
  const warning = data.warning ? `<p class="agent-answer-warning">${esc(data.warning)}</p>` : '';
  const reply = data.reply || data.error || tx('Agent 服务暂不可用','Agent service is unavailable');
  agentAnswerEl.innerHTML = `
    <div class="agent-answer-head">
      <span class="agent-answer-badge">${icon('spark')} ${esc(tx('Agent 回答'))}</span>
      <span class="agent-answer-q">${esc(tx('问题：'))}${esc(question)}</span>
      ${provider}
    </div>
    ${warning}
    <div class="agent-answer-text">${formatAgentText(reply)}</div>
    ${agentRefsHtml(data.courses, data.subtitles)}
    <div class="agent-answer-foot">
      <span>${esc(tx('回答基于站内课程索引与字幕生成，内容仅供参考。'))}</span>
      <button type="button" id="agentToSearch">${esc(tx('改用搜索查看课程 →'))}</button>
    </div>`;
  document.querySelector('#agentToSearch').addEventListener('click', () => {
    const keyword = (lastAgentAnswer?.keywords || [])[0] || lastAgentQuestion;
    searchInputEl.value = keyword;
    query = keyword;
    setSearchMode('search');
    agentAnswerEl.hidden = true;
    load();
    document.querySelector('#resultsSection').scrollIntoView({behavior:'smooth', block:'start'});
  });
}

function showAgentLoading(question) {
  grid.hidden = true;
  emptyEl.hidden = true;
  subHitsEl.hidden = true;
  summaryEl.hidden = true;
  titleEl.textContent = tx('Agent 问答','Agent Q&A');
  descEl.textContent = tx('Agent 会检索站内课程与字幕，再给出回答。','The agent answers using the courses and captions indexed on this site.');
  kickerEl.innerHTML = `AGENT Q&A <span>·</span> ${tx('站内课程问答','Grounded in the course index')}`;
  agentAnswerEl.hidden = false;
  agentAnswerEl.innerHTML = `<div class="agent-answer-head">
      <span class="agent-answer-badge">${icon('spark')} ${esc(tx('Agent 回答'))}</span>
      <span class="agent-answer-q">${esc(tx('问题：'))}${esc(question)}</span>
    </div>
    <div class="agent-answer-loading"><i></i> ${esc(tx('正在检索站内课程…'))}</div>`;
  document.querySelector('#resultsSection').scrollIntoView({behavior:'smooth', block:'start'});
}

async function askAgent(message) {
  if (!message) { searchInputEl.focus(); return; }
  showAgentLoading(message);
  try {
    const res = await fetch('/api/agent', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({message, conversation_id: homeAgentConversationId}),
    });
    let data = {};
    try { data = await res.json(); } catch (_) {}
    if (data.conversation_id) homeAgentConversationId = data.conversation_id;
    if (!res.ok && !data.error) {
      data = {error: tx('Agent 服务暂不可用','Agent service is unavailable')};
    }
    renderAgentAnswer(data, message);
  } catch (e) {
    renderAgentAnswer({error: tx('网络错误，请稍后重试。','Network error. Please try again.')}, message);
  }
}

function runSearch() {
  query = searchInputEl.value.trim();
  if (!query) { searchInputEl.focus(); return; }
  if (searchMode === 'agent') { askAgent(query); return; }
  agentAnswerEl.hidden = true;
  lastAgentAnswer = null;
  load();
  document.querySelector('#resultsSection').scrollIntoView({behavior:'smooth', block:'start'});
}

document.querySelectorAll('.search-mode-btn').forEach(btn => btn.addEventListener('click', () => {
  const next = btn.dataset.mode;
  setSearchMode(next);
  searchInputEl.focus();
  if (next === 'search' && query && grid.hidden && lastAgentAnswer) {
    const keyword = (lastAgentAnswer.keywords || [])[0] || query;
    searchInputEl.value = keyword;
    query = keyword;
    agentAnswerEl.hidden = true;
    load();
    document.querySelector('#resultsSection').scrollIntoView({behavior:'smooth', block:'start'});
  }
}));

// ── 搜索事件 ──────────────────────────────────────────────────────────────
searchFormEl.addEventListener('submit', e => {
  e.preventDefault();
  runSearch();
});
document.querySelectorAll('.popular button').forEach(b => b.addEventListener('click', () => {
  searchInputEl.value = b.dataset.query;
  query = b.dataset.query;
  if (searchMode === 'agent') {
    askAgent(query);
  } else {
    agentAnswerEl.hidden = true;
    lastAgentAnswer = null;
    load();
    document.querySelector('#resultsSection').scrollIntoView({behavior:'smooth'});
  }
}));
document.querySelectorAll('.category').forEach(b => b.addEventListener('click', () => {
  document.querySelectorAll('.category').forEach(x => x.classList.remove('active'));
  b.classList.add('active'); category = b.dataset.category;
  if (searchMode === 'agent') setSearchMode('search');
  agentAnswerEl.hidden = true;
  lastAgentAnswer = null;
  load();
}));
document.querySelectorAll('.view-tabs button').forEach(b => b.addEventListener('click', () => {
  document.querySelectorAll('.view-tabs button').forEach(x => x.classList.remove('selected'));
  b.classList.add('selected'); sort = b.dataset.view; render();
}));
document.querySelector('#clearSearch').addEventListener('click', () => {
  query = ''; category = '全部';
  searchInputEl.value = '';
  agentAnswerEl.hidden = true;
  lastAgentAnswer = null;
  if (searchMode === 'agent') setSearchMode('search');
  document.querySelectorAll('.category').forEach(x => x.classList.toggle('active', x.dataset.category === '全部'));
  load();
});
document.querySelector('#filterBtn').addEventListener('click', () => toast(tx('选择上方分类即可筛选课程','Choose a subject above to filter courses')));
document.querySelector('#loadMore').addEventListener('click', () => toast(tx('运行同步命令后会自动更新课程列表','The course list updates after syncing the catalog')));
document.querySelector('#demoSearch').addEventListener('click', () => {
  setSearchMode('search');
  searchInputEl.value = '特征向量';
  query = '特征向量'; agentAnswerEl.hidden = true; lastAgentAnswer = null; load();
  document.querySelector('#resultsSection').scrollIntoView({behavior:'smooth'});
});

// 账户入口：直接进入账户管理页（/account），不再弹窗
fetch('/api/account')
  .then(response => response.ok ? response.json() : null)
  .then(data => {
    if (data && data.user) {
      currentUser = data.user;
      document.querySelector('#loginBtn').textContent = data.user.display_name;
      render();
    }
  })
  .catch(() => {});

document.querySelector('#langBtn').addEventListener('click', () => {
  language = language === 'zh' ? 'en' : 'zh';
  localStorage.setItem('guozhen-language', language);
  applyLanguage();
  setSearchMode(searchMode);
  if (lastAgentAnswer && !agentAnswerEl.hidden) renderAgentAnswer(lastAgentAnswer, lastAgentQuestion);
  renderSubtitleHits(subtitleHits);
  if (!document.querySelector('#applyModal').classList.contains('hidden')) renderPlans(applyType);
  render(); renderSources();
});
// ── 顶部导航：滑动下划线 ────────────────────────────────────────────────
const mainNav = document.querySelector('.main-nav');
const navIndicator = document.querySelector('.nav-indicator');
const navSections = [
  {id: 'discover', link: mainNav && mainNav.querySelector('a[href="#discover"]')},
  {id: 'how', link: mainNav && mainNav.querySelector('a[href="#how"]')},
  {id: 'sources', link: mainNav && mainNav.querySelector('a[href="#sources"]')},
].filter(section => section.link);

function moveNavIndicator() {
  if (!mainNav || !navIndicator) return;
  const active = mainNav.querySelector('a.active');
  if (!active) { navIndicator.style.width = '0px'; return; }
  navIndicator.style.width = `${active.offsetWidth}px`;
  navIndicator.style.transform = `translateX(${active.offsetLeft}px)`;
}

function setActiveNav(link) {
  if (!mainNav || !link || link.classList.contains('active')) return;
  mainNav.querySelectorAll('a').forEach(item => item.classList.toggle('active', item === link));
  moveNavIndicator();
}

if (mainNav && navIndicator) {
  let navLockUntil = 0;
  const releaseNavLock = () => { navLockUntil = 0; };
  mainNav.querySelectorAll('a[href^="#"]').forEach(link => {
    link.addEventListener('click', () => {
      // 平滑滚动期间不让 scrollspy 抢回选中态（滚动结束或超时后恢复）
      navLockUntil = performance.now() + 2600;
      setActiveNav(link);
    });
  });
  window.addEventListener('scrollend', releaseNavLock);

  let navTicking = false;
  window.addEventListener('scroll', () => {
    if (navTicking) return;
    navTicking = true;
    requestAnimationFrame(() => {
      navTicking = false;
      if (navLockUntil && performance.now() < navLockUntil) return;
      navLockUntil = 0;
      let current = navSections[0] && navSections[0].link;
      for (const section of navSections) {
        const el = document.getElementById(section.id);
        if (el && el.getBoundingClientRect().top <= 140) current = section.link;
      }
      // 页面滚到底时，最后一个区块可能永远到不了顶部阈值
      const atBottom = Math.ceil(window.innerHeight + window.scrollY)
        >= document.documentElement.scrollHeight - 2;
      if (atBottom && navSections.length) current = navSections[navSections.length - 1].link;
      setActiveNav(current);
    });
  }, {passive: true});

  window.addEventListener('resize', moveNavIndicator);
  window.addEventListener('load', moveNavIndicator);
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(moveNavIndicator);
  moveNavIndicator();
}

// ── 移动端菜单 ──────────────────────────────────────────────────────────
const menuBtn = document.querySelector('#menuBtn');
const mobileMenu = document.querySelector('#mobileMenu');

function setMobileMenu(open) {
  if (!menuBtn || !mobileMenu) return;
  mobileMenu.hidden = !open;
  menuBtn.setAttribute('aria-expanded', open ? 'true' : 'false');
  menuBtn.setAttribute('aria-label', open ? tx('关闭菜单','Close menu') : tx('打开菜单','Open menu'));
}

if (menuBtn && mobileMenu) {
  menuBtn.addEventListener('click', event => {
    event.stopPropagation();
    setMobileMenu(mobileMenu.hidden);
  });
  mobileMenu.addEventListener('click', () => setMobileMenu(false));
  document.querySelector('#mobileApplyBtn').addEventListener('click', event => {
    event.stopPropagation();
    setMobileMenu(false);
    document.querySelector('#applyBtn').click();
  });
  document.addEventListener('click', event => {
    if (mobileMenu.hidden) return;
    if (event.target.closest('#mobileMenu') || event.target.closest('#menuBtn')) return;
    setMobileMenu(false);
  });
  window.addEventListener('resize', () => {
    if (window.innerWidth > 620) setMobileMenu(false);
  });
}

document.addEventListener('keydown', e => {
  if ((e.metaKey||e.ctrlKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); document.querySelector('#searchInput').focus(); }
  if (e.key === 'Escape') {
    document.querySelector('#applyModal').classList.add('hidden');
    setMobileMenu(false);
  }
});

load();
loadSources();
applyLanguage();
setSearchMode(searchMode);
