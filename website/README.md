# Qcom VoLTE Website (`qcom-volte.octoooo.com`)

Static bilingual (`zh-CN` / `en`) website deployed on Cloudflare Workers Static Assets (`passport-volte-site`), serving canonical domain `https://qcom-volte.octoooo.com/` (with permanent `301` redirects from legacy `qcom32-volte.octoooo.com` and `passport-volte.octoooo.com`), paired with Cloudflare R2 release downloads (`qcom-downloads.octoooo.com`) and GitHub Releases (`Octo-o-o-o/qcom-volte`).

## Build & Verify

```bash
cd website
npm test
```

Zero third-party npm packages are required: `scripts/build.mjs` and `tests/site.test.mjs` run natively on Node.js 20+ built-in `node:test`.
