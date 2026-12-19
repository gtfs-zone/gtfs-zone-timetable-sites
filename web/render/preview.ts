// Renders a few feeds' pages and the site-wide ones from live data into
// .preview/ with the render step's runner, then serves them as the website
// bucket would, with /_data/ passed on to the data origin.
//
//   pnpm build && pnpm preview:pages mbta greyhound [--port 4322]
//
// DATA_ORIGIN picks the data (default https://sites.gtfs.zone); DATA_DIR
// reads a directory instead, as `pnpm pull-data` fills it.
import { execFileSync } from 'node:child_process';
import { cpSync, createReadStream, existsSync, rmSync, statSync } from 'node:fs';
import { createServer } from 'node:http';
import { extname, join, normalize, resolve } from 'node:path';
import { parseArgs } from 'node:util';
import { fileURLToPath } from 'node:url';

const { values, positionals } = parseArgs({
  allowPositionals: true,
  options: { port: { type: 'string', default: '4322' } },
});
if (!positionals.length) throw new Error('name the slugs to render: pnpm preview:pages mbta greyhound');

const web = fileURLToPath(new URL('..', import.meta.url));
const preview = join(web, '.preview');
const site = join(preview, 'site');
const env = { ...process.env };
if (!env.DATA_DIR && !env.DATA_ORIGIN) env.DATA_ORIGIN = 'https://sites.gtfs.zone';
const origin = env.DATA_ORIGIN?.replace(/\/+$/, '');

rmSync(preview, { recursive: true, force: true });
execFileSync(process.execPath, [join(web, 'render', 'run.ts'), '--out', join(preview, 'run'), '--only', positionals.join(',')], {
  env,
  stdio: 'inherit',
});
cpSync(join(web, 'dist', 'client'), site, { recursive: true });
cpSync(join(preview, 'run', 'objects'), site, { recursive: true });

const TYPES: Record<string, string> = {
  '.html': 'text/html; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.json': 'application/json',
  '.xml': 'application/xml',
  '.svg': 'image/svg+xml',
  '.txt': 'text/plain; charset=utf-8',
};

function file(pathname: string): string | undefined {
  const path = normalize(join(site, decodeURIComponent(pathname)));
  if (!path.startsWith(site)) return undefined;
  const candidate = pathname.endsWith('/') ? join(path, 'index.html') : path;
  return existsSync(candidate) && statSync(candidate).isFile() ? candidate : undefined;
}

createServer(async (req, res) => {
  const url = new URL(req.url ?? '/', 'http://preview.invalid');
  if (url.pathname.startsWith('/_data/')) {
    if (!origin) {
      const local = normalize(join(resolve(env.DATA_DIR!), url.pathname.replace(/^\/_data\/v\d+\//, '')));
      if (local.startsWith(resolve(env.DATA_DIR!)) && existsSync(local)) {
        res.writeHead(200, { 'Content-Type': TYPES[extname(local)] ?? 'application/octet-stream' });
        createReadStream(local).pipe(res);
      } else {
        res.writeHead(404).end();
      }
      return;
    }
    const headers: Record<string, string> = {};
    if (req.headers.range) headers.Range = req.headers.range;
    const upstream = await fetch(`${origin}${url.pathname}`, { headers });
    res.writeHead(upstream.status, {
      'Content-Type': upstream.headers.get('content-type') ?? 'application/octet-stream',
      ...(upstream.headers.get('content-range') ? { 'Content-Range': upstream.headers.get('content-range')! } : {}),
      'Accept-Ranges': 'bytes',
    });
    res.end(Buffer.from(await upstream.arrayBuffer()));
    return;
  }
  const found = file(url.pathname);
  if (found) {
    res.writeHead(200, { 'Content-Type': TYPES[extname(found)] ?? 'application/octet-stream' });
    createReadStream(found).pipe(res);
    return;
  }
  res.writeHead(404, { 'Content-Type': TYPES['.html'] });
  createReadStream(join(site, 'error.html')).pipe(res);
}).listen(Number(values.port), () => {
  console.log(`[preview] http://localhost:${values.port}/ (${positionals.map((slug) => `/${slug}/`).join(', ')})`);
});
