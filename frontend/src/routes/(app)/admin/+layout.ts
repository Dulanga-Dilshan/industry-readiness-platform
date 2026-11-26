import { auth } from '$lib/auth.svelte';
import { redirect } from '@sveltejs/kit';

export const load = () => {
	if (auth.user?.role !== 'admin') redirect(307, '/dashboard');
};
