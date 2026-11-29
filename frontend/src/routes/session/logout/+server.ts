import { REFRESH_COOKIE, backendPost, clearRefreshCookie } from '$lib/server/backend';
import type { RequestHandler } from '@sveltejs/kit';

export const POST: RequestHandler = async ({ cookies, getClientAddress }) => {
	const refresh = cookies.get(REFRESH_COOKIE);
	if (refresh) await backendPost('/auth/logout', { refresh_token: refresh }, getClientAddress());
	clearRefreshCookie(cookies);
	return new Response(null, { status: 204 });
};
