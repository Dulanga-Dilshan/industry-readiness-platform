import { apiUrl } from './config';
import { auth } from './auth.svelte';
import { ApiError } from './errors';

export { ApiError };

type Query = Record<string, string | number | boolean | undefined | null>;

export interface ApiOptions {
	method?: string;
	body?: unknown;
	headers?: Record<string, string>;
	query?: Query;
	signal?: AbortSignal;
	/** Skip the Authorization header (register). */
	anonymous?: boolean;
}

export function buildUrl(path: string, query?: Query) {
	const params = new URLSearchParams();
	for (const [k, v] of Object.entries(query ?? {})) {
		if (v !== undefined && v !== null && v !== '') params.set(k, String(v));
	}
	const qs = params.toString();
	return apiUrl(path) + (qs ? `?${qs}` : '');
}

async function send(path: string, opts: ApiOptions, token: string | null) {
	const binary = opts.body instanceof Blob ? opts.body : undefined;
	return fetch(path, {
		method: opts.method ?? (opts.body !== undefined ? 'POST' : 'GET'),
		headers: {
			...opts.headers,
			...(opts.body !== undefined ? { 'Content-Type': binary?.type || 'application/json' } : {}),
			...(token ? { Authorization: `Bearer ${token}` } : {})
		},
		body: binary ?? (opts.body !== undefined ? JSON.stringify(opts.body) : undefined),
		signal: opts.signal
	});
}

const AUTH_CODES = new Set(['invalid_token', 'not_authenticated']);

export async function apiResponse(url: string, opts: ApiOptions = {}): Promise<Response> {
	const token = opts.anonymous ? null : await auth.getToken();
	let res = await send(url, opts, token);

	// Expired/invalid access token: refresh once (shared across concurrent callers) and retry.
	// Visitors (no token sent) just get the error so public pages can show a "log in" state.
	if (res.status === 401 && token) {
		const err = await ApiError.fromResponse(res.clone());
		if (AUTH_CODES.has(err.code)) {
			if (await auth.refresh()) {
				res = await send(url, opts, auth.token);
			} else {
				auth.expire(location.pathname + location.search);
				throw err;
			}
		}
	}

	if (!res.ok) throw await ApiError.fromResponse(res);
	return res;
}

export async function api<T>(path: string, opts: ApiOptions = {}): Promise<T> {
	const res = await apiResponse(buildUrl(path, opts.query), opts);
	if (res.status === 204) return undefined as T;
	return (await res.json()) as T;
}
