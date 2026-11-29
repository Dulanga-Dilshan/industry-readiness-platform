import { auth } from '$lib/auth.svelte';

// Access token lives in memory only, so the app renders client-side after the session is restored.
export const ssr = false;

export const load = async () => {
	await auth.init(); // silent session restore (no network call for first-time visitors)
};
