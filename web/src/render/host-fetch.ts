// A fetch for plain-HTTP GETs that sends its own Host header. Garage's website
// endpoint picks the bucket by Host, and fetch() always sends the URL's host,
// so a reader inside the cluster reaching the endpoint by its service name
// needs this to name the website.
import { request } from 'node:http';

export function hostFetch(host: string): typeof fetch {
  return (input, init) =>
    new Promise<Response>((resolve, reject) => {
      const url = new URL(input instanceof Request ? input.url : String(input));
      if (url.protocol !== 'http:') {
        reject(new Error(`${url.origin}: a Host override needs http://`));
        return;
      }
      const headers = Object.fromEntries(new Headers(init?.headers));
      const req = request(url, { method: 'GET', headers: { ...headers, host } }, (res) => {
        const chunks: Buffer[] = [];
        res.on('data', (chunk: Buffer) => chunks.push(chunk));
        res.on('error', reject);
        res.on('end', () => {
          const out = new Headers();
          for (const [name, value] of Object.entries(res.headers)) {
            if (value !== undefined) out.set(name, Array.isArray(value) ? value.join(', ') : value);
          }
          const status = res.statusCode ?? 502;
          const body = status === 204 || status === 304 ? null : Buffer.concat(chunks);
          resolve(new Response(body, { status, headers: out }));
        });
      });
      req.on('error', reject);
      init?.signal?.addEventListener('abort', () => req.destroy(new Error('aborted')));
      req.end();
    });
}
