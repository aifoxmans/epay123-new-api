const backend = /^\/(?:api|v1|v1beta|v1alpha|pg|mj|suno|kling|fal|upload)(?:\/|$)|^\/(?:fast|relax|turbo)\/mj(?:\/|$)|^\/dashboard\/billing\/(?:usage|subscription)$/;

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (!backend.test(url.pathname)) return env.ASSETS.fetch(request);
    if (url.hostname !== 'ai.epay123.net') return new Response(null, { status: 404 });
    url.hostname = 'api.epay123.net';
    url.protocol = 'https:';
    url.port = '';
    const upstream = new Request(url, request);
    upstream.headers.set('X-Forwarded-Host', 'ai.epay123.net');
    upstream.headers.set('X-Forwarded-Proto', 'https');
    return fetch(upstream, { redirect: 'manual', cf: { cacheEverything: false, cacheTtl: 0 } });
  },
};
