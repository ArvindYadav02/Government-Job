const dataOrigin = 'https://arvindyadav02.github.io/Government-Job';
const dataPaths = new Set(['/data/jobs.json', '/data/institutes.json', '/data/status.json']);

export default {
  async fetch(request, env) {
    const path = new URL(request.url).pathname;
    if (!dataPaths.has(path) || !['GET', 'HEAD'].includes(request.method)) {
      return env.ASSETS.fetch(request);
    }

    try {
      const response = await fetch(dataOrigin + path, {
        method: request.method,
        redirect: 'manual',
        signal: AbortSignal.timeout(5000),
      });
      if (response.ok && response.headers.get('content-type')?.includes('application/json')) {
        return new Response(response.body, {
          headers: {
            'content-type': 'application/json; charset=utf-8',
            'cache-control': 'public, max-age=120',
            'x-government-job-feed': 'live',
          },
        });
      }
    } catch {
      // The bundled dataset keeps the site usable during a temporary origin outage.
    }

    return env.ASSETS.fetch(request);
  },
};
