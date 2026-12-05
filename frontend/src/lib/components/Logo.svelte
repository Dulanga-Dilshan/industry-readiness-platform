<script lang="ts">
	let { size = 32, label = false }: { size?: number; label?: boolean } = $props();
</script>

<span class="brand">
	<span class="tile" style="width:{size}px;height:{size}px"><img src="/logo.svg" alt="" width={size} height={size} /></span>
	{#if label}<span class="word">Industry Readiness</span>{/if}
</span>

<style>
	.brand { display: inline-flex; align-items: center; gap: 10px; }
	.tile { display: inline-flex; flex: none; padding: 0; border-radius: 8px; }
	img { display: block; width: 100%; height: 100%; }
	.word { font-weight: 700; font-size: 1.0625rem; letter-spacing: -0.01em; color: var(--color-foreground); white-space: nowrap; }
	/* the navy corner of the mark vanishes on dark backgrounds, so sit it on a light tile there */
	@media (prefers-color-scheme: dark) {
		.tile { background: #fff; padding: 3px; }
	}
</style>
