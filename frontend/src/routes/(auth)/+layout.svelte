<script lang="ts">
	import Logo from '$lib/components/Logo.svelte';
	let { children } = $props();
</script>

<main class="auth">
	<div class="wrap">
		<div class="mark"><Logo size={52} /></div>
		<div class="card panel">{@render children()}</div>
	</div>
</main>

<style>
	.auth { min-height: calc(100dvh - var(--nav-h)); display: grid; place-items: center; padding: var(--space-6) var(--space-5); background: var(--color-background); }
	.wrap { width: 100%; max-width: 420px; display: flex; flex-direction: column; align-items: center; gap: var(--space-5); }
	.panel { width: 100%; padding: var(--space-6); box-shadow: var(--shadow-card); }
</style>
