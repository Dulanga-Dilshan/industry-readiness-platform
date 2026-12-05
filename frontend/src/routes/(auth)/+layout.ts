import { auth } from '$lib/auth.svelte';
import { redirect } from '@sveltejs/kit';

export const load = async () => {
	await auth.init();
	if (auth.user) redirect(307, auth.user.role === 'admin' ? '/admin' : '/');
};
