<script lang="ts">
	import { Building2 } from '@lucide/svelte';

	let { src, large = false }: { src?: string | null; large?: boolean } = $props();

	// Remember which URL failed (not just "failed"), so switching to another job tries its logo again.
	let failedSrc = $state<string | null>(null);
	const showImage = $derived(!!src && src !== failedSrc);
</script>

<!-- decorative: the company name is always shown as text next to it -->
<span class="logo" class:lg={large} class:has-img={showImage} aria-hidden="true">
	{#if showImage}
		{#key src}
			<img {src} alt="" loading="lazy" decoding="async" referrerpolicy="no-referrer" onerror={() => (failedSrc = src ?? null)} />
		{/key}
	{:else}
		<Building2 size={large ? 28 : 20} />
	{/if}
</span>

<style>
	.logo { flex: none; width: 40px; height: 40px; display: grid; place-items: center; overflow: hidden; border-radius: 10px; background: var(--color-muted); color: var(--color-muted-foreground); border: 1px solid var(--color-border); }
	.logo.lg { width: 56px; height: 56px; border-radius: 14px; }
	/* white tile so dark or transparent logos stay visible in dark mode */
	.logo.has-img { background: #fff; }
	img { display: block; width: 100%; height: 100%; min-width: 0; min-height: 0; padding: 3px; object-fit: contain; }
</style>
