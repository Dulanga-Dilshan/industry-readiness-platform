import { env } from '$env/dynamic/private';
import { env as publicEnv } from '$env/dynamic/public';
import type { Cookies } from '@sveltejs/kit';

/** Server-side backend address: BACKEND_URL, else PUBLIC_API_URL, else localhost:8000. */
export const backendUrl = () =>
	(env.BACKEND_URL || publicEnv.PUBLIC_API_URL || 'http://localhost:8000').replace(/\/$/, '');

export const REFRESH_COOKIE = 'refresh_token';
const FOURTEEN_DAYS = 14 * 24 * 60 * 60;

/** The refresh token lives only in an httpOnly cookie, scoped to /session so it is never sent elsewhere. */
export function setRefreshCookie(cookies: Cookies, token: string, secure: boolean) {
	cookies.set(REFRESH_COOKIE, token, {
		path: '/session',
		httpOnly: true,
		sameSite: 'strict',
		secure,
		maxAge: FOURTEEN_DAYS
	});
}

export function clearRefreshCookie(cookies: Cookies) {
	cookies.delete(REFRESH_COOKIE, { path: '/session' });
}

export function fail(status: number, code: string, message: string) {
	return new Response(JSON.stringify({ code, message }), {
		status,
		headers: { 'content-type': 'application/json' }
	});
}

/** Call a backend auth endpoint with a JSON body. */
export async function backendPost(path: string, body: unknown, clientIp: string) {
	try {
		return await fetch(`${backendUrl()}/api/v1${path}`, {
			method: 'POST',
			headers: { 'content-type': 'application/json', 'x-forwarded-for': clientIp },
			body: JSON.stringify(body)
		});
	} catch (e) {
		console.error(`[backend] cannot reach ${backendUrl()}:`, (e as Error).message);
		return null;
	}
}
