/* 服务条款 / 隐私政策：中英切换与公共文案 */
'use strict';

(function () {
  const TITLES = {
    terms: {zh: '服务条款 · 果真Server', en: 'Terms of Service · GuozhenServer'},
    privacy: {zh: '隐私政策 · 果真Server', en: 'Privacy Policy · GuozhenServer'},
  };
  const TEXT = {
    brand: ['果真Server', 'GuozhenServer'],
    navDiscover: ['发现课程', 'Discover courses'],
    navAbout: ['关于', 'About'],
    navPrivacy: ['隐私政策', 'Privacy Policy'],
    navBack: ['返回首页', 'Back to home'],
    back: ['← 返回首页', '← Back to home'],
    footerDesc: [
      '真实公开课数据开放平台 · 课程内容及播放由原平台提供',
      'Open Course Data Platform · Course content and playback are provided by the original platforms',
    ],
    footerCopyright: ['© 2026 果真Server', '© 2026 GuozhenServer'],
    footerGithub: ['GitHub 开源', 'Open source on GitHub'],
  };

  const page = document.body.dataset.legalPage === 'privacy' ? 'privacy' : 'terms';
  let lang = localStorage.getItem('guozhen-language') === 'en' ? 'en' : 'zh';

  function apply() {
    const en = lang === 'en';
    document.documentElement.lang = en ? 'en' : 'zh-CN';
    document.title = TITLES[page][lang];
    document.querySelector('#zhContent').hidden = en;
    document.querySelector('#enContent').hidden = !en;
    document.querySelector('#langBtn').textContent = en ? '中文' : 'EN';
    document.querySelectorAll('[data-i18n]').forEach(el => {
      const pair = TEXT[el.dataset.i18n];
      if (pair) el.textContent = pair[en ? 1 : 0];
    });
    document.querySelectorAll('.brand').forEach(el => {
      el.setAttribute('aria-label', en ? 'GuozhenServer home' : '果真首页');
    });
    document.querySelectorAll('.brand img').forEach(el => {
      el.setAttribute('alt', en ? 'GuozhenServer logo' : '果真Server logo');
    });
    const favicon = document.querySelector('link[rel="icon"]');
    if (favicon) favicon.href = en ? '/logos/favicon-en.svg?v=20261129' : '/logos/favicon-zh.svg?v=20261129';
  }

  document.querySelector('#langBtn').addEventListener('click', () => {
    lang = lang === 'zh' ? 'en' : 'zh';
    localStorage.setItem('guozhen-language', lang);
    apply();
  });

  apply();
})();
