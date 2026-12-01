import { cp, mkdir, readFile, readdir, rm, stat } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const root = fileURLToPath(new URL('../', import.meta.url));
const source = path.join(root, 'src');
const output = path.join(root, 'dist');

if (path.resolve(output) !== path.join(path.resolve(root), 'dist')) {
  throw new Error('Unsafe output path');
}

await rm(output, { recursive: true, force: true });
await mkdir(output, { recursive: true });
await cp(source, output, { recursive: true });

const files = [];
async function collect(directory) {
  for (const entry of await readdir(directory, { withFileTypes: true })) {
    const absolute = path.join(directory, entry.name);
    if (entry.isDirectory()) await collect(absolute);
    else files.push(absolute);
  }
}
await collect(output);

const htmlIdsCache = new Map();
async function getIdsForHtml(htmlPath) {
  if (htmlIdsCache.has(htmlPath)) return htmlIdsCache.get(htmlPath);
  const content = await readFile(htmlPath, 'utf8');
  const ids = new Set([...content.matchAll(/\bid="([^"]+)"/g)].map((m) => m[1]));
  htmlIdsCache.set(htmlPath, ids);
  return ids;
}

async function resolveStaticTarget(file, rawPathname) {
  let candidate = rawPathname.startsWith('/')
    ? path.join(output, rawPathname.slice(1))
    : path.resolve(path.dirname(file), rawPathname);

  const rel = path.relative(output, candidate);
  if (rel.startsWith('..') || path.isAbsolute(rel)) {
    return { error: `path leaves output: ${rawPathname}` };
  }

  const probes = [];
  if (rawPathname === '/' || rawPathname.endsWith('/')) {
    probes.push(path.join(candidate, 'index.html'));
  } else {
    probes.push(candidate);
    if (!path.extname(candidate)) {
      probes.push(`${candidate}.html`, path.join(candidate, 'index.html'));
    }
  }

  for (const probe of probes) {
    const probeRel = path.relative(output, probe);
    if (probeRel.startsWith('..') || path.isAbsolute(probeRel)) continue;
    try {
      if ((await stat(probe)).isFile()) return { target: probe };
    } catch { /* try next clean-URL candidate */ }
  }
  return { error: `missing ${rawPathname}` };
}

const errors = [];
for (const file of files.filter((name) => name.endsWith('.html'))) {
  const html = await readFile(file, 'utf8');
  const localIds = await getIdsForHtml(file);
  for (const match of html.matchAll(/(?:src|href)="([^"]+)"/g)) {
    const reference = match[1];
    if (/^(?:[a-z]+:|\/\/)/i.test(reference)) continue;
    const hashIdx = reference.indexOf('#');
    const rawPathPart = (hashIdx >= 0 ? reference.slice(0, hashIdx) : reference).split('?')[0];
    const rawFragment = hashIdx >= 0 ? reference.slice(hashIdx + 1) : '';
    let pathname = '';
    let fragment = '';
    try {
      pathname = decodeURIComponent(rawPathPart);
      fragment = rawFragment ? decodeURIComponent(rawFragment) : '';
    } catch {
      errors.push(`${path.relative(output, file)}: invalid URI encoding in ${reference}`);
      continue;
    }

    if (!pathname) {
      if (fragment && !localIds.has(fragment)) {
        errors.push(`${path.relative(output, file)}: missing in-page anchor #${fragment}`);
      }
      continue;
    }

    const resolved = await resolveStaticTarget(file, pathname);
    if (resolved.error) {
      errors.push(`${path.relative(output, file)}: ${resolved.error} (${reference})`);
      continue;
    }
    if (fragment && resolved.target.endsWith('.html')) {
      const targetIds = await getIdsForHtml(resolved.target);
      if (!targetIds.has(fragment)) {
        errors.push(`${path.relative(output, file)}: missing fragment #${fragment} in ${path.relative(output, resolved.target)}`);
      }
    }
  }
}

if (errors.length) {
  throw new Error(`Static reference check failed:\n${errors.join('\n')}`);
}
console.log(`Built ${files.length} files to ${path.relative(root, output)}/`);
