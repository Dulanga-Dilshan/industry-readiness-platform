import { auth } from '$lib/auth.svelte';
import { error } from '@sveltejs/kit';
import type { LayoutLoad } from './$types';

export const load: LayoutLoad = async ({ parent }) => {
	await parent();
	if (auth.user?.role !== 'admin') error(403, 'Administrator access is required.');
};
