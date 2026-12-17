// Rendered pages on disk, so a restart or a deploy of the same render code
// starts warm. A page is one file: a JSON header line (key, status, headers,
// data deps) and the body. Pages of other render versions are removed on open:
// their HTML names assets the running build may not have.
import { createHash, randomBytes } from 'node:crypto';
import { open as openFile, mkdir, readdir, readFile, rename, rm, unlink, writeFile } from 'node:fs/promises';
import { join } from 'node:path';

import type { CachedPage } from './page-cache';

interface Header {
  key: string;
  status: number;
  headers: [string, string][];
  deps: [string, string][];
}

interface Stored {
  file: string;
  size: number;
  deps: [string, string][];
}

const SUFFIX = '.page';
const VERSION_PREFIX = 'v-';
// Enough for the header line of any page; a longer one is read whole.
const HEADER_READ = 64 * 1024;

function fileName(key: string): string {
  return `${createHash('sha256').update(key).digest('hex').slice(0, 40)}${SUFFIX}`;
}

function encode(key: string, page: CachedPage): Buffer {
  const header: Header = { key, status: page.status, headers: page.headers, deps: page.deps };
  return Buffer.concat([Buffer.from(`${JSON.stringify(header)}\n`), page.body]);
}

function parseHeader(bytes: Buffer): { header: Header; bodyStart: number } | undefined {
  const end = bytes.indexOf(0x0a);
  if (end < 0) return undefined;
  return { header: JSON.parse(bytes.subarray(0, end).toString('utf8')) as Header, bodyStart: end + 1 };
}

export class PagesOnDisk {
  readonly dir: string;
  /** Every page's file, size and deps, least recently used first; filled by `open`. */
  private stored = new Map<string, Stored>();
  private total = 0;
  private opened: Promise<void> | undefined;
  private scanned = false;
  private readonly root: string;

  constructor(
    root: string,
    version: string,
    readonly maxBytes: number,
  ) {
    this.root = root;
    this.dir = join(root, `${VERSION_PREFIX}${version.replace(/[^\w.-]/g, '_')}`);
  }

  get bytes(): number {
    return this.total;
  }

  get size(): number {
    return this.stored.size;
  }

  /**
   * Lists the pages already on disk and drops other versions' pages. Pages are
   * read and written before it is done; the bound on bytes holds once it is.
   */
  open(): Promise<void> {
    this.opened ??= this.scan();
    return this.opened;
  }

  private async scan(): Promise<void> {
    await mkdir(this.dir, { recursive: true });
    for (const entry of await readdir(this.root, { withFileTypes: true })) {
      const path = join(this.root, entry.name);
      if (entry.isDirectory() && entry.name.startsWith(VERSION_PREFIX) && path !== this.dir) {
        await rm(path, { recursive: true, force: true });
      }
    }
    const found: { key: string; stored: Stored; mtime: number }[] = [];
    for (const name of await readdir(this.dir)) {
      const file = join(this.dir, name);
      if (!name.endsWith(SUFFIX)) {
        // A temp file a crash left mid-write.
        await unlink(file).catch(() => {});
        continue;
      }
      const read = await readHeader(file).catch(() => undefined);
      if (!read || fileName(read.header.key) !== name) {
        await unlink(file).catch(() => {});
        continue;
      }
      found.push({ key: read.header.key, stored: { file, size: read.size, deps: read.header.deps }, mtime: read.mtime });
    }
    found.sort((a, b) => a.mtime - b.mtime);
    // Written since the scan began: the newer entry stays.
    const written = this.stored;
    this.stored = new Map();
    this.total = 0;
    for (const { key, stored } of found) {
      if (!written.has(key)) this.add(key, stored);
    }
    for (const [key, stored] of written) this.add(key, stored);
    this.scanned = true;
    await this.evict();
  }

  /** The deps of the page at `key` as listed, undefined when it is not on disk or not listed yet. */
  deps(key: string): [string, string][] | undefined {
    return this.stored.get(key)?.deps;
  }

  async read(key: string): Promise<CachedPage | undefined> {
    const file = join(this.dir, fileName(key));
    let bytes: Buffer;
    try {
      bytes = await readFile(file);
    } catch (error) {
      if ((error as NodeJS.ErrnoException).code !== 'ENOENT') console.warn(`[pages] ${key}: ${error}`);
      this.drop(key);
      return undefined;
    }
    let parsed;
    try {
      parsed = parseHeader(bytes);
    } catch {
      parsed = undefined;
    }
    if (!parsed || parsed.header.key !== key) {
      await this.delete(key);
      return undefined;
    }
    const { header, bodyStart } = parsed;
    const listed = this.stored.get(key);
    if (listed) {
      this.stored.delete(key);
      this.stored.set(key, listed);
    } else {
      this.add(key, { file, size: bytes.byteLength, deps: header.deps });
    }
    return { status: header.status, headers: header.headers, deps: header.deps, body: bytes.subarray(bodyStart) };
  }

  /** Writes to a temp file and renames it over the page's file, so a reader never sees half a page. */
  async write(key: string, page: CachedPage): Promise<void> {
    const file = join(this.dir, fileName(key));
    const bytes = encode(key, page);
    const temp = `${file}.${process.pid}.${randomBytes(4).toString('hex')}.tmp`;
    await mkdir(this.dir, { recursive: true });
    try {
      await writeFile(temp, bytes);
      await rename(temp, file);
    } catch (error) {
      await unlink(temp).catch(() => {});
      throw error;
    }
    this.drop(key);
    this.add(key, { file, size: bytes.byteLength, deps: page.deps });
    await this.evict();
  }

  async delete(key: string): Promise<void> {
    this.drop(key);
    await unlink(join(this.dir, fileName(key))).catch(() => {});
  }

  private add(key: string, stored: Stored): void {
    this.stored.set(key, stored);
    this.total += stored.size;
  }

  private drop(key: string): void {
    const stored = this.stored.get(key);
    if (!stored) return;
    this.stored.delete(key);
    this.total -= stored.size;
  }

  private async evict(): Promise<void> {
    if (!this.scanned) return;
    for (const [key, stored] of this.stored) {
      if (this.total <= this.maxBytes) break;
      this.drop(key);
      await unlink(stored.file).catch(() => {});
    }
  }
}

async function readHeader(file: string): Promise<{ header: Header; size: number; mtime: number }> {
  const handle = await openFile(file);
  try {
    const info = await handle.stat();
    const buffer = Buffer.alloc(Math.min(HEADER_READ, info.size));
    await handle.read(buffer, 0, buffer.length, 0);
    const parsed = parseHeader(buffer) ?? parseHeader(await handle.readFile());
    if (!parsed) throw new Error(`${file}: no header`);
    return { header: parsed.header, size: info.size, mtime: info.mtimeMs };
  } finally {
    await handle.close();
  }
}
