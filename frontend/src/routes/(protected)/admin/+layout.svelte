<script lang="ts">
	import { page } from '$app/state';
	let { children } = $props();
	const tabs = [
		{ href: '/admin', label: 'Overview' },
		{ href: '/admin/data', label: 'Data & ingest' },
		{ href: '/admin/advisor', label: 'Advisor' },
		{ href: '/admin/audit', label: 'Audit log' }
	];
</script>

<div class="page">
	<div class="page-head" style="margin-bottom:var(--space-4)"><h1>{page.url.pathname === '/admin' ? 'Admin dashboard' : 'Admin'}</h1></div>
	<nav class="segmented" aria-label="Admin sections" style="margin-bottom:var(--space-5)">
		{#each tabs as t (t.href)}
			<a href={t.href} class="seg" aria-current={page.url.pathname === t.href ? 'page' : undefined}>{t.label}</a>
		{/each}
	</nav>
	{@render children()}
</div>

<style>
	nav { max-width: 100%; flex-wrap: wrap; }
	.seg { display: inline-flex; align-items: center; min-height: 36px; padding: 0 1rem; font-size: 0.875rem; text-decoration: none; color: var(--color-foreground); }
	.seg + .seg { border-left: 1px solid var(--color-border); }
	.seg:hover { background: var(--color-muted); }
	.seg[aria-current='page'] { background: var(--color-primary); color: var(--color-on-primary); }
</style>
