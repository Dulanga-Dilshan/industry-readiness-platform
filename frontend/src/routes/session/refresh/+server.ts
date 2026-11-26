import {
	REFRESH_COOKIE,
	backendPost,
	clearRefreshCookie,
	fail,
	setRefreshCookie
} from '$lib/server/backend';
import { json, type RequestHandler } from '@sveltejs/kit';

export const POST: RequestHandler = async ({ cookies, url, getClientAddress }) => {
	const refresh = cookies.get(REFRESH_COOKIE);
	if (!refresh) return fail(401, 'not_authenticated', 'No session');

	const res = await backendPost('/auth/refresh', { refresh_token: refresh }, getClientAddress());
	if (!res) return fail(502, 'backend_unreachable', 'Cannot reach the server.');

	const data = await res.json().catch(() => ({ code: 'bad_response', message: res.statusText }));
	if (!res.ok) {
		// Only drop the cookie when the token itself was rejected, not on a transient failure.
		if (res.status === 401) clearRefreshCookie(cookies);
		return json(data, { status: res.status });
	}

	// Rotation: the old token is dead, so the new one must be stored right away.
	setRefreshCookie(cookies, data.refresh_token, url.protocol === 'https:');
	return json({ access_token: data.access_token, expires_in: data.expires_in });
};
