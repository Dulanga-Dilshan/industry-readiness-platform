import { auth } from '$lib/auth.svelte';
import { chat } from '$lib/chat.svelte';
import { profileStore } from '$lib/profile.svelte';
import { redirect } from '@sveltejs/kit';

export const load = async ({ url }) => {
	await auth.init();
	if (!auth.user) {
		redirect(307, `/login?next=${encodeURIComponent(url.pathname + url.search)}`);
	}
	chat.load(auth.user.id);
	await profileStore.load();
};
