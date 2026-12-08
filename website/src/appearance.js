(() => {
  const root = document.documentElement;
  root.dataset.enhanced = 'true';
  // Explicit language URLs (/ for zh-CN, /en/ for en) never auto-redirect so search crawlers index both cleanly.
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
