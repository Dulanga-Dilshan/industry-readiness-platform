<script lang="ts">
	import { onMount } from 'svelte';
	import { page } from '$app/state';
	import Sidebar from '$lib/components/Sidebar.svelte';
	import { PanelLeftOpen } from '@lucide/svelte';

	let { children } = $props();

	const small = () => matchMedia('(max-width: 900px)').matches;
	let open = $state(true);

	onMount(() => {
		let saved: string | null = null;
		try { saved = localStorage.getItem('sidebar'); } catch { /* ignore */ }
		open = small() ? false : saved !== 'closed';
	});

	function set(v: boolean) {
		open = v;
		try { if (!small()) localStorage.setItem('sidebar', v ? 'open' : 'closed'); } catch { /* ignore */ }
	}

	// on narrow screens the sidebar is an overlay: close it after navigating
	$effect(() => {
		void page.url.pathname;
		void page.url.search;
		if (small()) open = false;
	});
</script>

<div class="shell" class:collapsed={!open}>
	{#if open}
		<Sidebar onclose={() => set(false)} />
		<button class="scrim" aria-label="Close sidebar" onclick={() => set(false)}></button>
	{/if}
	<main>
		{#if !open}
			<button class="reopen" onclick={() => set(true)} aria-label="Open sidebar" title="Open sidebar"><PanelLeftOpen size={18} aria-hidden="true" /></button>
		{/if}
		{@render children()}
	</main>
</div>

<style>
	.shell { display: flex; height: 100dvh; background: var(--color-background); }
	main { flex: 1; min-width: 0; height: 100dvh; overflow-y: auto; position: relative; }
	.scrim { display: none; }
	.reopen { position: fixed; top: 12px; left: 12px; z-index: 20; width: 36px; height: 36px; display: grid; place-items: center; border: 1px solid var(--color-border); border-radius: 8px; background: var(--color-card); color: var(--color-muted-foreground); cursor: pointer; }
	.reopen:hover { color: var(--color-foreground); background: var(--color-muted); }
	:global(.shell.collapsed .page) { padding-top: 64px; }

	@media (max-width: 900px) {
		.shell > :global(.sidebar) { position: fixed; inset: 0 auto 0 0; z-index: 30; box-shadow: 0 0 40px rgb(0 0 0 / 0.2); }
		.scrim { display: block; position: fixed; inset: 0; z-index: 25; border: 0; background: rgb(0 0 0 / 0.35); }
	}
</style>
