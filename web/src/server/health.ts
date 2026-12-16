// /_health for Gatus: up when root.json can be read.
import type { DataReader } from './reader';

export async function health(reader: DataReader): Promise<Response> {
  const headers = { 'Content-Type': 'application/json', 'Cache-Control': 'no-store' };
  try {
    const root = await reader.read('root.json');
    const body = { ok: !!root, root: root?.etag ?? null };
    return new Response(JSON.stringify(body), { status: root ? 200 : 503, headers });
  } catch (error) {
    return new Response(JSON.stringify({ ok: false, error: String(error) }), { status: 503, headers });
  }
}
