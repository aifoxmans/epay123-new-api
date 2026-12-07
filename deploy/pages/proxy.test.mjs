import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';

const js = await readFile(new URL('./_worker.js', import.meta.url), 'utf8');
const { default: worker } = await import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'));

test('UI deep links stay on Pages and preview hosts cannot use the production API', async () => {
  const env = { ASSETS: { fetch: () => new Response('site') } };
  assert.equal(await (await worker.fetch(new Request('https://ai.epay123.net/dashboard/overview'), env)).text(), 'site');
  assert.equal((await worker.fetch(new Request('https://preview.pages.dev/api/user/self'), env)).status, 404);
});

test('preserve upstream body, login headers, cookies and streaming response', async t => {
  const stream = new Response('data: hi\n\n', {headers: {'Set-Cookie':'refresh=example; Secure; HttpOnly'}});
  t.mock.method(globalThis, 'fetch', async (req, opts) => {
    assert.equal(req.url, 'https://api.epay123.net/api/user/login?from=console');
    assert.equal(req.headers.get('Origin'), 'https://ai.epay123.net');
    assert.equal(req.headers.get('Cookie'), 'refresh=old');
    assert.equal(await req.text(), 'example');
    assert.equal(opts.redirect, 'manual');
    return stream;
  });
  const request = new Request('https://ai.epay123.net/api/user/login?from=console', {
    method:'POST', headers:{ Origin:'https://ai.epay123.net', Cookie:'refresh=old' }, body:'example',
  });
  assert.equal(await worker.fetch(request, {}), stream);
});
