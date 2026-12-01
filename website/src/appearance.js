(() => {
  const root = document.documentElement;
  root.dataset.enhanced = 'true';
  let savedLang = null;
  try {
    const v = localStorage.getItem('qcom-volte-lang');
    if (v === 'zh-CN' || v === 'en') savedLang = v;
  } catch {}
  let language = savedLang || 'zh-CN';
  if (!savedLang) {
    try {
      const preferred = navigator.languages?.[0] || navigator.language;
      if (typeof preferred === 'string' && preferred.trim()) {
        const tag = preferred.trim();
        if (/^(zh|zho|chi|cmn|yue)([-_]|$)/i.test(tag)) language = 'zh-CN';
        else if (!/^(c|posix|und|unknown)$/i.test(tag) && /^[a-z]{2,3}([-_][a-z0-9]{1,8})*$/i.test(tag)) language = 'en';
      }
    } catch { /* Keep Chinese if language detection is unavailable. */ }
  }
  root.dataset.systemLanguage = language;
  const neutralTarget = { '/': '/en/', '/index.html': '/en/', '/guide': '/en/guide', '/guide.html': '/en/guide' }[location.pathname];
  if (!savedLang && neutralTarget && language === 'en') {
    location.replace(`${neutralTarget}${location.search}${location.hash}`);
    return;
  }
  const media = window.matchMedia('(prefers-color-scheme: dark)');
  let preference = 'system';
  try {
    const saved = localStorage.getItem('qcom-volte-theme')
      || localStorage.getItem('qcom32-volte-theme')
      || localStorage.getItem('passport-volte-theme');
    if (['system', 'light', 'dark'].includes(saved)) preference = saved;
  } catch {}
  const resolved = preference === 'system' ? (media.matches ? 'dark' : 'light') : preference;
  root.dataset.appearance = preference;
  root.dataset.theme = resolved;
  const themeColor = document.querySelector('meta[name="theme-color"]');
  if (themeColor) themeColor.content = resolved === 'dark' ? '#171d19' : '#f4f5f0';
})();
