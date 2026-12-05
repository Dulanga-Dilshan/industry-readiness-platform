<script lang="ts">
	import '../app.css';
	import { untrack } from 'svelte';
	import Navbar from '$lib/components/Navbar.svelte';
	import { auth } from '$lib/auth.svelte';
	import { chat } from '$lib/chat.svelte';
	import { profileStore } from '$lib/profile.svelte';

	let { children } = $props();

	// keep per-user stores in step with the signed-in user, on every page
	$effect(() => {
		const id = auth.user?.role === 'student' ? auth.user.id : undefined;
		untrack(() => {
			if (id) {
				chat.load(id);
				void profileStore.ensure(id);
			} else {
				chat.reset();
				profileStore.reset();
			}
		});
	});
</script>

{#if auth.user?.role !== 'admin'}<Navbar />{/if}
{@render children()}
