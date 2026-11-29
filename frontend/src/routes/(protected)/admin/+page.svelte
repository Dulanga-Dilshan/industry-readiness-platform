<script lang="ts">
	import { api } from '$lib/api';
	import { formatDateTime } from '$lib/format';
	import { resource } from '$lib/resource.svelte';
	import type { IngestRun } from '$lib/types';
	import { ArrowRight, ClipboardList, Database, Sparkles } from '@lucide/svelte';

	const runs = resource((signal) => api<IngestRun[]>('/admin/ingest/runs', { query: { limit: 1 }, signal }));
	const advisor = resource((signal) => api<{ index_state: string }>('/admin/advisor/status', { signal }));
	const lastRun = $derived(runs.data?.[0]);
</script>

<svelte:head><title>Admin dashboard · Industry Readiness</title></svelte:head>

<div class="grid grid-3">
	<a class="card tool" href="/admin/data">
		<span class="icon"><Database size={22} aria-hidden="true" /></span>
		<h2>Data &amp; ingest</h2>
		<p>Manage collection settings, start a scrape, and review ingest runs.</p>
		{#if lastRun}
			<span class="hint">Latest run · {lastRun.status} · {formatDateTime(lastRun.started_at)}</span>
		{:else if runs.data}
			<span class="hint">No ingest runs recorded</span>
		{:else if runs.error}
			<span class="hint">Run status unavailable</span>
		{/if}
		<span class="action">Open data tools <ArrowRight size={16} aria-hidden="true" /></span>
	</a>
	<a class="card tool" href="/admin/advisor">
		<span class="icon"><Sparkles size={22} aria-hidden="true" /></span>
		<h2>Advisor</h2>
		<p>Manage providers, inspect usage, and check the knowledge index.</p>
		{#if advisor.data}
			<span class="hint">Knowledge index · {advisor.data.index_state.replaceAll('_', ' ')}</span>
		{:else if advisor.error}
			<span class="hint">Advisor status unavailable</span>
		{/if}
		<span class="action">Open Advisor tools <ArrowRight size={16} aria-hidden="true" /></span>
	</a>
	<a class="card tool" href="/admin/audit">
		<span class="icon"><ClipboardList size={22} aria-hidden="true" /></span>
		<h2>Audit log</h2>
		<p>Review recorded changes to settings, services, and community content.</p>
		<span class="action">View audit log <ArrowRight size={16} aria-hidden="true" /></span>
	</a>
</div>

<style>
	.tool { display: flex; flex-direction: column; align-items: flex-start; gap: var(--space-3); padding: var(--space-5); color: inherit; text-decoration: none; box-shadow: var(--shadow-card); }
	.tool:hover { border-color: var(--color-primary); }
	.tool p { color: var(--color-muted-foreground); }
	.icon { width: 44px; height: 44px; display: grid; place-items: center; border-radius: 12px; background: var(--color-brand-tint); color: var(--color-primary); }
	.action { display: flex; align-items: center; gap: 6px; margin-top: auto; padding-top: var(--space-2); color: var(--color-primary); font-weight: 600; }
</style>
