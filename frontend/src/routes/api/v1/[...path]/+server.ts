import { backendUrl, fail } from '$lib/server/backend';
import type { RequestHandler } from '@sveltejs/kit';

/**
 * Same-origin proxy to the FastAPI backend. Means: no CORS, one URL scheme in dev and prod,
 * and SSE streams straight through (the body is passed on without buffering).
 */
const PASS_REQUEST = ['authorization', 'content-type', 'accept', 'x-cv-filename'];
const PASS_RESPONSE = [
	'content-type', 'content-disposition', 'x-content-type-options', 'retry-after',
	'x-session-id', 'cache-control', 'x-accel-buffering'
];

const handler: RequestHandler = async ({ request, params, url, getClientAddress }) => {
	const path = params.path ?? '';

	// Token-issuing endpoints must go through /session/* so the refresh token stays in the httpOnly cookie.
	if (path.startsWith('auth/') && path !== 'auth/register') {
		return fail(404, 'not_found', 'Not found');
	}

	const headers = new Headers();
	for (const h of PASS_REQUEST) {
		const v = request.headers.get(h);
		if (v) headers.set(h, v);
	}
	headers.set('x-forwarded-for', getClientAddress());

	const hasBody = request.method !== 'GET' && request.method !== 'HEAD';
	const streamUpload = path === 'me/cvs' && request.method === 'POST';
	let upstream: Response;
	try {
		const options: RequestInit & { duplex?: 'half' } = {
			method: request.method,
			headers,
			body: streamUpload ? request.body : hasBody ? await request.arrayBuffer() : undefined,
			signal: request.signal // client aborts (Stop button) cancel the upstream call too
		};
		if (streamUpload) options.duplex = 'half';
		upstream = await fetch(`${backendUrl()}/api/v1/${path}${url.search}`, options);
	} catch (e) {
		if (request.signal.aborted) return new Response(null, { status: 499 });
		console.error(`[proxy] cannot reach ${backendUrl()}:`, (e as Error).message);
		return fail(502, 'backend_unreachable', 'Cannot reach the server. Please try again.');
	}

	const out = new Headers();
	for (const h of PASS_RESPONSE) {
		const v = upstream.headers.get(h);
		if (v) out.set(h, v);
	}
	return new Response(upstream.body, { status: upstream.status, headers: out });
};

export const GET = handler;
export const POST = handler;
export const PUT = handler;
export const PATCH = handler;
export const DELETE = handler;
