import { auth } from '$lib/auth.svelte';
import { redirect } from '@sveltejs/kit';
import type { LayoutLoad } from './$types';

// Access token lives in memory only, so the app renders client-side after the session is restored.
export const ssr = false;

export const load: LayoutLoad = async ({ url }) => {
	await auth.init(); // silent session restore (no network call for first-time visitors)
	if (auth.user?.role === 'admin' && url.pathname !== '/admin' && !url.pathname.startsWith('/admin/')) {
		redirect(307, '/admin');
	}
};
