import { auth } from '$lib/auth.svelte';
import { redirect } from '@sveltejs/kit';

/** Advisor, Profile, Dashboard and Admin need a signed-in user. */
export const load = async ({ url }) => {
	await auth.init();
	if (!auth.user) redirect(307, `/login?next=${encodeURIComponent(url.pathname + url.search)}`);
};
