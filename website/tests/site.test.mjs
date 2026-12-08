import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile, stat } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  applyRelease,
  buildReleaseAssetNames,
  menuLabel,
  selectRelease,
  RELEASE_TAG,
  MIRROR_BASE,
  REPOSITORY_URL,
  VERIFICATION_SCOPE,
} from '../src/site.js';
import worker from '../worker.mjs';

const root = fileURLToPath(new URL('../', import.meta.url));
const dist = path.join(root, 'dist');
const ALL_HTML_PAGES = ['index.html', 'guide.html', '404.html', 'en/index.html', 'en/guide.html', 'en/404.html'];

test('verification scope distinguishes calls, registration and unimplemented features', () => {
  assert.match(VERIFICATION_SCOPE.verifiedCalls, /46001/);
  assert.match(VERIFICATION_SCOPE.priv, /venice/);
  assert.match(VERIFICATION_SCOPE.priv, /46003\/46011/);
  assert.match(VERIFICATION_SCOPE.priv, /pending live SIM check/i);
  assert.match(VERIFICATION_SCOPE.android12, /com\.passport\.volte/);
  assert.match(VERIFICATION_SCOPE.android12, /not yet live-verified/);
  assert.match(VERIFICATION_SCOPE.telecom, /one 46011 unit.*speakerphone.*silent earpiece/);
  assert.match(VERIFICATION_SCOPE.mobile, /untested/);
  assert.match(VERIFICATION_SCOPE.imsSms, /not implemented/);
  assert.match(VERIFICATION_SCOPE.emergencyCalls, /not supported/);
  assert.equal(VERIFICATION_SCOPE.oldReleaseHasEditionGate, false);
});

test('bilingual pages warn about unverified editions, EFS backup, Priv scope and old release gate', async () => {
  for (const rel of ['index.html', 'guide.html', 'en/index.html', 'en/guide.html']) {
    const html = await readFile(path.join(dist, rel), 'utf8');
    assert.match(html, /oslo/);
    assert.match(html, /venice/);
    assert.match(html, /46001/);
    assert.match(html, /46003/);
    assert.match(html, /149/);
    assert.match(html, /v1\.2\.4-r1/);
    assert.match(html, /v1\.2\.5-r1/);
    assert.ok(html.includes(RELEASE_TAG));
    assert.match(html, /wichita/);
    assert.match(html, /keian/);
    assert.match(html, /wseries/);
    assert.match(html, /windermere/);
    assert.match(html, /modemst1/);
    assert.match(html, /modemst2/);
    assert.match(html, /fsg/);
    assert.doesNotMatch(html, /全系|all editions supported/i);
    for (const match of html.matchAll(/https:\/\/(?:qcom-downloads\.octoooo\.com|github\.com\/Octo-o-o-o\/qcom-volte\/releases\/download)\/([^"\s]+)/g)) {
      assert.ok(match[1].startsWith(`${RELEASE_TAG}/`), `stale download path in ${rel}: ${match[1]}`);
    }
    if (rel.startsWith('en/')) {
      assert.match(html, /still permit one-click writes/i);
      assert.ok(html.includes(`upgrade to ${RELEASE_TAG}`));
      assert.match(html, /not tests on a failing real device/i);
      assert.match(html, /not supported or certified/i);
      assert.match(html, /inspection log/i);
      assert.match(html, /speakerphone.*silent earpiece/i);
      assert.match(html, /SMS over IMS is not implemented/i);
    } else {
      assert.match(html, /仍允许对未经验证版本一键写入/);
      assert.ok(html.includes(`升级至 ${RELEASE_TAG}`));
      assert.match(html, /未在故障真机上验证/);
      assert.match(html, /紧急呼叫不支持/);
      assert.match(html, /检查日志/);
      assert.match(html, /免提.*听筒无声/);
      assert.match(html, /IMS 短信未实现/);
    }
  }
});

test('guides explain combined preflight, Priv venice AAQ289, ROM jni copy and TOC parity', async () => {
  for (const rel of ['guide.html', 'en/guide.html']) {
    const html = await readFile(path.join(dist, rel), 'utf8');
    assert.match(html, /\.DI\.4\.0\.1-00158-M8974AAAAANAZM-1/);
    assert.match(html, /AAAAANAZM/);
    assert.match(html, /AAB982/);
    assert.match(html, /AAQ289/);
    assert.match(html, /MPSS\.BO\.2\.6/);
    assert.match(html, /(?:离线\/模拟验证|offline or with mocks only)/);
    assert.match(html, /cp -r src\/qmi-imsa-probe packages\/services\/Qcom32VolteIms\/jni/);
    assert.match(html, /--delete-ims-profile/);
    assert.match(html, /prepare-oslo-rom --apply/);

    const tocIds = [...html.matchAll(/<li><a href="#([^"]+)">/g)].map((m) => m[1]);
    const sectionIds = [...html.matchAll(/<section class="guide-section" id="([^"]+)">/g)].map((m) => m[1]);
    assert.equal(tocIds.length, 15, `expected 15 TOC items in ${rel}`);
    assert.deepEqual(tocIds, sectionIds, `TOC order/coverage mismatch in ${rel}`);
  }
});

function collectIds(html) {
  return [...html.matchAll(/\bid="([^"]+)"/g)].map((m) => m[1]);
}

test('dist contains all bilingual pages, security headers, and brand assets', async () => {
  const required = [
    ...ALL_HTML_PAGES,
    '_headers',
    'robots.txt',
    'sitemap.xml',
    'assets/icon.png',
    'assets/app-icon.png',
    'assets/og-card.png',
  ];
  for (const rel of required) {
    const info = await stat(path.join(dist, rel));
    assert.equal(info.isFile(), true, `missing ${rel}`);
    assert.ok(info.size > 0, `empty ${rel}`);
  }
});

test('all HTML pages have zero CSP-violating inline styles/handlers, zero duplicate IDs, and zero unused SVG symbols', async () => {
  for (const rel of ALL_HTML_PAGES) {
    const html = await readFile(path.join(dist, rel), 'utf8');
    assert.doesNotMatch(html, /\sstyle\s*=/i, `CSP-violating inline style attribute in ${rel}`);
    assert.doesNotMatch(html, /\son[a-z]+\s*=/i, `CSP-violating inline event handler in ${rel}`);
    const ids = collectIds(html);
    assert.equal(new Set(ids).size, ids.length, `duplicate id in ${rel}`);

    const symbols = [...html.matchAll(/<symbol id="([^"]+)"/g)].map((m) => m[1]);
    for (const sym of symbols) {
      assert.ok(html.includes(`href="#${sym}"`), `unused SVG symbol #${sym} in ${rel}`);
    }
  }
});

test('Chinese and English pages maintain symmetric section anchor IDs for language switcher', async () => {
  const zhHome = await readFile(path.join(dist, 'index.html'), 'utf8');
  const enHome = await readFile(path.join(dist, 'en/index.html'), 'utf8');
  assert.deepEqual(new Set(collectIds(zhHome)), new Set(collectIds(enHome)));

  const zhGuide = await readFile(path.join(dist, 'guide.html'), 'utf8');
  const enGuide = await readFile(path.join(dist, 'en/guide.html'), 'utf8');
  assert.deepEqual(collectIds(zhGuide), collectIds(enGuide));
});

test('pages use canonical qcom-volte.octoooo.com domain and cross-link bb10-volte', async () => {
  for (const rel of [...ALL_HTML_PAGES, 'robots.txt', 'sitemap.xml']) {
    const content = await readFile(path.join(dist, rel), 'utf8');
    assert.equal(content.includes('passport-volte.octoooo.com'), false, `stale legacy domain in ${rel}`);
    assert.equal(content.includes('qcom32-volte.octoooo.com'), false, `stale legacy domain in ${rel}`);
    assert.equal(content.includes('passport-android11-volte.octoooo.com'), false, `stale intermediate domain in ${rel}`);
    assert.equal(content.includes('passport-downloads.octoooo.com'), false, `stale legacy mirror in ${rel}`);
    assert.equal(content.includes('qcom32-downloads.octoooo.com'), false, `stale legacy mirror in ${rel}`);
    assert.equal(content.includes('Octo-o-o-o/passport-android11-volte'), false, `stale legacy repo in ${rel}`);
    assert.equal(content.includes('Octo-o-o-o/qcom32-volte'), false, `stale legacy repo in ${rel}`);
  }
  for (const rel of ['index.html', 'en/index.html']) {
    const html = await readFile(path.join(dist, rel), 'utf8');
    assert.match(html, /https:\/\/qcom-volte\.octoooo\.com\//);
    assert.match(html, /https:\/\/bb10-volte\.octoooo\.com\//);
    assert.match(html, /https:\/\/github\.com\/Octo-o-o-o\/bb10-volte/);
    assert.match(html, /https:\/\/bbtools\.octoooo\.com\//);
    assert.match(html, /OctoBBTools/);
    assert.ok(html.includes(`${MIRROR_BASE}/${RELEASE_TAG}/qcom-volte-2.0.6-r1-windows-x64.exe`));
    assert.ok(html.includes(`${REPOSITORY_URL}/releases/download/${RELEASE_TAG}/qcom-volte-2.0.6-r1-windows-x64.exe`));
    assert.ok(html.includes(`${MIRROR_BASE}/${RELEASE_TAG}/QcomVolteIms-2.16-r1-platform.apk`));
    assert.ok(html.includes('oslo'));
    assert.ok(html.includes('venice'));
    assert.ok(html.includes('AAW068'));
    assert.ok(html.includes('AAV985'));
    assert.ok(html.includes('imsqmidaemon'));
    assert.ok(html.includes('com.passport.volte'));
    assert.ok(html.includes('.agents/skills/qcom-volte'));
  }
  for (const rel of ALL_HTML_PAGES) {
    const html = await readFile(path.join(dist, rel), 'utf8');
    assert.match(html, /https:\/\/bbtools\.octoooo\.com\//, `missing OctoBBTools link in ${rel}`);
    assert.match(html, /Android 11 \/ 12/);
    assert.match(html, /BlackBerry 10/);
  }
});

test('all bilingual pages enforce PolyForm-Noncommercial-1.0.0 + Commercial dual-licensing with zero stale Apache-2.0 claims', async () => {
  for (const rel of ['index.html', 'guide.html', 'en/index.html', 'en/guide.html']) {
    const html = await readFile(path.join(dist, rel), 'utf8');
    assert.equal(html.includes('Apache-2.0'), false, `stale Apache-2.0 in ${rel}`);
    assert.equal(html.includes('Apache License'), false, `stale Apache License in ${rel}`);
    assert.ok(html.includes('PolyForm'), `missing PolyForm license declaration in ${rel}`);
    assert.ok(html.includes('octoooo@octoooo.com'), `missing commercial license email in ${rel}`);
    assert.ok(html.includes('COMMERCIAL-LICENSE.md'), `missing COMMERCIAL-LICENSE.md link in ${rel}`);
  }
});

test('worker 301-redirects legacy domains with security/cache headers and matches _headers HSTS/CSP', async () => {
  const headersFile = await readFile(path.join(dist, '_headers'), 'utf8');
  assert.match(headersFile, /Strict-Transport-Security:\s*max-age=31536000; includeSubDomains/);

  for (const legacyHost of ['qcom32-volte.octoooo.com', 'passport-volte.octoooo.com']) {
    const redirectRes = await worker.fetch(new Request(`https://${legacyHost}/en/guide?from=old`), {
      ASSETS: { fetch: async () => new Response('unexpected') },
    });
    assert.equal(redirectRes.status, 301);
    assert.equal(redirectRes.headers.get('location'), 'https://qcom-volte.octoooo.com/en/guide?from=old');
    assert.match(redirectRes.headers.get('cache-control') || '', /max-age=3600/);
    assert.match(redirectRes.headers.get('strict-transport-security') || '', /max-age=31536000/);
  }

  const canonicalRes = await worker.fetch(new Request('https://qcom-volte.octoooo.com/guide'), {
    ASSETS: { fetch: async (req) => new Response(`ok:${new URL(req.url).pathname}`, { status: 200 }) },
  });
  assert.equal(canonicalRes.status, 200);
  assert.equal(await canonicalRes.text(), 'ok:/guide');
  assert.match(canonicalRes.headers.get('strict-transport-security') || '', /max-age=31536000/);
  assert.equal(canonicalRes.headers.get('x-frame-options'), 'DENY');

  const wranglerCfg = JSON.parse(await readFile(path.join(root, 'wrangler.jsonc'), 'utf8'));
  assert.equal(wranglerCfg.workers_dev, false);
});

test('appearance.js avoids auto-redirecting crawlers and preserves theme preference', async () => {
  const appJs = await readFile(path.join(dist, 'appearance.js'), 'utf8');
  assert.match(appJs, /qcom-volte-theme/);
  assert.doesNotMatch(appJs, /location\.replace/);
  assert.doesNotMatch(appJs, /\/en\/index\.html/);
  assert.doesNotMatch(appJs, /\/en\/guide\.html/);
});

test('all indexable pages have valid JSON-LD, OG/Twitter tags, sitemap lastmod, llms.txt and IndexNow key', async () => {
  for (const rel of ['index.html', 'en/index.html', 'guide.html', 'en/guide.html']) {
    const html = await readFile(path.join(dist, rel), 'utf8');
    assert.match(html, /meta name="robots" content="index, follow/);
    assert.match(html, /meta name="twitter:title"/);
    assert.match(html, /meta property="og:image:width" content="1200"/);
    const ldMatch = html.match(/<script type="application\/ld\+json">([\s\S]*?)<\/script>/);
    assert.ok(ldMatch, `missing JSON-LD in ${rel}`);
    const parsed = JSON.parse(ldMatch[1]);
    assert.equal(parsed['@context'], 'https://schema.org');
    const types = parsed['@graph'].map((node) => node['@type']);
    if (rel.endsWith('index.html')) {
      for (const t of ['Organization', 'WebSite', 'SoftwareApplication', 'FAQPage']) {
        assert.ok(types.includes(t), `${rel}: missing JSON-LD ${t}`);
      }
    } else {
      for (const t of ['TechArticle', 'BreadcrumbList']) {
        assert.ok(types.includes(t), `${rel}: missing JSON-LD ${t}`);
      }
    }
  }
  const sitemap = await readFile(path.join(dist, 'sitemap.xml'), 'utf8');
  assert.match(sitemap, /<lastmod>/);
  const llms = await readFile(path.join(dist, 'llms.txt'), 'utf8');
  assert.match(llms, /https:\/\/qcom-volte\.octoooo\.com\//);
  const key = (await readFile(path.join(dist, '18ef537b13c32a601ecd0a34ba7793e3.txt'), 'utf8')).trim();
  assert.equal(key, '18ef537b13c32a601ecd0a34ba7793e3');
});

test('selectRelease, applyRelease and menuLabel validate full v2.0.6-r1 asset set with Multi-ABI IMS 2.16', () => {
  const names = buildReleaseAssetNames(RELEASE_TAG);
  assert.deepEqual(Object.values(names).sort(), [
    'qcom-volte-2.0.6-r1-windows-x64.exe', 'qcom-volte-2.0.6-r1-windows-x64.exe.sha256',
    'QcomVolteManager-2.0.6-r1.apk', 'QcomVolteManager-2.0.6-r1.apk.sha256',
    'QcomVolteIms-2.16-r1-platform.apk', 'QcomVolteIms-2.16-r1-platform.apk.sha256',
    'qcom-volte-2.0.6-r1-portable.zip', 'qcom-volte-2.0.6-r1-portable.zip.sha256',
    'qcom-volte-2.0.6-r1-source.zip', 'qcom-volte-2.0.6-r1-source.zip.sha256', 'SHA256SUMS.txt',
  ].sort());
  assert.equal(buildReleaseAssetNames('v2.0.5-r1')['rom-apk'], 'QcomVolteIms-2.15-r1-platform.apk');
  assert.equal(buildReleaseAssetNames('v2.0.4-r1')['rom-apk'], 'QcomVolteIms-2.14-r1-platform.apk');
  assert.equal(buildReleaseAssetNames('v2.0.3-r1')['rom-apk'], 'QcomVolteIms-2.13-r1-platform.apk');
  assert.equal(buildReleaseAssetNames('v2.0.2-r1')['rom-apk'], 'QcomVolteIms-2.12-r1-platform.apk');
  assert.equal(buildReleaseAssetNames('v2.0.1-r1')['rom-apk'], 'QcomVolteIms-2.11-r1-platform.apk');
  assert.equal(selectRelease(null), null);
  assert.equal(selectRelease([{ tag_name: RELEASE_TAG, draft: true, assets: [] }]), null);

  const mockReleases = [
    {
      tag_name: RELEASE_TAG,
      draft: false,
      published_at: '2026-12-08T10:00:00Z',
      assets: Object.values(names).map((name) => ({ name })),
    },
  ];
  const selected = selectRelease(mockReleases);
  assert.ok(selected);
  assert.equal(selected.tag, RELEASE_TAG);
  assert.equal(
    selected.urls.windows,
    `${REPOSITORY_URL}/releases/download/${RELEASE_TAG}/qcom-volte-2.0.6-r1-windows-x64.exe`
  );
  assert.equal(
    selected.urls['rom-apk'],
    `${REPOSITORY_URL}/releases/download/${RELEASE_TAG}/QcomVolteIms-2.16-r1-platform.apk`
  );

  const nodes = {
    '[data-download="windows"]': [{ href: '' }],
    '[data-github-download="windows"]': [{ href: '' }],
    '[data-release-version]': [{ textContent: '' }],
    '[data-release-link]': [{ href: '' }],
    '[data-release-checksums]': [{ href: '' }],
    '[data-github-checksums]': [{ href: '' }],
  };
  applyRelease({ querySelectorAll: (sel) => nodes[sel] || [] }, selected);
  assert.equal(nodes['[data-download="windows"]'][0].href, `${MIRROR_BASE}/${RELEASE_TAG}/qcom-volte-2.0.6-r1-windows-x64.exe`);
  assert.equal(nodes['[data-github-checksums]'][0].href, `${REPOSITORY_URL}/releases/download/${RELEASE_TAG}/SHA256SUMS.txt`);
  assert.equal(nodes['[data-release-version]'][0].textContent, RELEASE_TAG);

  assert.equal(menuLabel('en', true), 'Close navigation menu');
  assert.equal(menuLabel('en', false), 'Open navigation menu');
  assert.equal(menuLabel('zh-CN', true), '关闭导航菜单');
  assert.equal(menuLabel('zh-CN', false), '打开导航菜单');
});

test('both home pages include all 11 fallback assets on each mirror', async () => {
  for (const rel of ['index.html', 'en/index.html']) {
    const html = await readFile(path.join(dist, rel), 'utf8');
    for (const name of Object.values(buildReleaseAssetNames(RELEASE_TAG))) {
      for (const base of [MIRROR_BASE, `${REPOSITORY_URL}/releases/download`]) {
        assert.ok(html.includes(`${base}/${RELEASE_TAG}/${name}"`), `missing ${name} in ${rel}`);
      }
    }
  }
});
