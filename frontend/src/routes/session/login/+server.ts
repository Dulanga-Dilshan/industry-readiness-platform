import { backendPost, fail, setRefreshCookie } from '$lib/server/backend';
import { json, type RequestHandler } from '@sveltejs/kit';

export const POST: RequestHandler = async ({ request, cookies, url, getClientAddress }) => {
	const body = await request.json().catch(() => null);
	if (!body) return fail(422, 'validation_error', 'body: invalid JSON');

	const res = await backendPost('/auth/login', body, getClientAddress());
	if (!res) return fail(502, 'backend_unreachable', 'Cannot reach the server. Please try again.');

	const data = await res.json().catch(() => ({ code: 'bad_response', message: res.statusText }));
	if (!res.ok) {
		const headers = new Headers();
		const retry = res.headers.get('retry-after');
		if (retry) headers.set('retry-after', retry);
		return json(data, { status: res.status, headers });
	}

	setRefreshCookie(cookies, data.refresh_token, url.protocol === 'https:');
	// The refresh token is deliberately NOT returned to the browser JS.
	return json({ access_token: data.access_token, expires_in: data.expires_in });
};
