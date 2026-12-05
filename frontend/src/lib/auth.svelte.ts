import { apiUrl } from './config';
import { goto } from '$app/navigation';
import { ApiError } from './errors';
import type { TokenInfo, User } from './types';

const REFRESH_SKEW_MS = 60_000; // refresh ~1 minute before expiry

/** Non-secret hint that a session cookie probably exists, so first-time visitors trigger no refresh call. */
const HINT = 'rs';
const hint = {
	set: () => { try { localStorage.setItem(HINT, '1'); } catch { /* ignore */ } },
	clear: () => { try { localStorage.removeItem(HINT); } catch { /* ignore */ } },
	has: () => { try { return localStorage.getItem(HINT) === '1'; } catch { return false; } }
};

class AuthState {
	/** Access token: memory only. The refresh token lives in an httpOnly cookie (see /session routes). */
	token = $state<string | null>(null);
	user = $state<User | null>(null);

	private expiresAt = 0;
	private inflight: Promise<boolean> | null = null;
	private initPromise: Promise<void> | null = null;
	private timer: ReturnType<typeof setTimeout> | undefined;

	private setSession(t: TokenInfo) {
		this.token = t.access_token;
		hint.set();
		this.expiresAt = Date.now() + t.expires_in * 1000;
		clearTimeout(this.timer);
		this.timer = setTimeout(() => void this.refresh(), Math.max(5_000, t.expires_in * 1000 - REFRESH_SKEW_MS));
	}

	/**
	 * Single-flight: refresh tokens are single-use, so concurrent callers must share one request.
	 */
	refresh(): Promise<boolean> {
		this.inflight ??= (async () => {
			try {
				const res = await fetch('/session/refresh', { method: 'POST' });
				if (!res.ok) return false;
				this.setSession((await res.json()) as TokenInfo);
				return true;
			} catch {
				return false;
			} finally {
				this.inflight = null;
			}
		})();
		return this.inflight;
	}

	private async loadUser() {
		if (!this.token) return;
		const res = await fetch(apiUrl('/me'), { headers: { Authorization: `Bearer ${this.token}` } });
		if (res.ok) this.user = (await res.json()) as User;
	}

	/** Restore a session from the cookie (called by route guards). Safe to call many times. */
	init(): Promise<void> {
		this.initPromise ??= (async () => {
			if (!hint.has()) return;
			if (await this.refresh()) await this.loadUser();
		})();
		return this.initPromise;
	}

	async login(email: string, password: string) {
		const res = await fetch('/session/login', {
			method: 'POST',
			headers: { 'Content-Type': 'application/json' },
			body: JSON.stringify({ email, password })
		});
		if (!res.ok) throw await ApiError.fromResponse(res);
		this.setSession((await res.json()) as TokenInfo);
		await this.loadUser();
		this.initPromise = Promise.resolve();
	}

	/** A valid access token, refreshing first if it is about to expire. */
	async getToken(): Promise<string | null> {
		if (this.token && Date.now() < this.expiresAt - REFRESH_SKEW_MS) return this.token;
		if (!this.token && !hint.has()) return null; // visitor: nothing to refresh
		await this.refresh();
		return this.token;
	}

	clear() {
		hint.clear();
		clearTimeout(this.timer);
		this.token = null;
		this.user = null;
		this.expiresAt = 0;
		this.initPromise = null;
	}

	async logout() {
		await fetch('/session/logout', { method: 'POST' }).catch(() => {});
		this.clear();
		await goto('/');
	}

	/** Session is gone (refresh failed): drop state and go to login, remembering where we were. */
	expire(returnTo?: string) {
		this.clear();
		const next = returnTo && returnTo !== '/login' ? `?next=${encodeURIComponent(returnTo)}` : '';
		void goto(`/login${next}`);
	}
}

export const auth = new AuthState();
