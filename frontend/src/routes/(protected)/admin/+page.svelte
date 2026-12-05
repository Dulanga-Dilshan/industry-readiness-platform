<script lang="ts">
	import { api } from '$lib/api';
	import DataState from '$lib/components/DataState.svelte';
	import { formatDateTime } from '$lib/format';
	import { resource } from '$lib/resource.svelte';
	import type { AdminOverview, AuditRow, IngestRun, ReadyResponse } from '$lib/types';

	const overview = resource((signal) => api<AdminOverview>('/admin/overview', { signal }));
	const health = resource((signal) => api<ReadyResponse>('/health/ready', { signal }));
	const advisor = resource((signal) => api<{ index_state: string; enabled_providers: string[] }>('/admin/advisor/status', { signal }));
	const runs = resource((signal) => api<IngestRun[]>('/admin/ingest/runs', { query: { limit: 1 }, signal }));
	const audit = resource((signal) => api<AuditRow[]>('/admin/audit', { query: { limit: 6 }, signal }));
	const topics = $derived(overview.data?.community.reduce((total, entry) => total + entry.topics, 0));
	const latest = $derived(runs.data?.[0]);
</script>

<svelte:head><title>Admin dashboard · Industry Readiness</title></svelte:head>

<div class="stack">
	<div class="grid grid-3">
		<a class="card metric" href="/admin/data"><span class="hint">Job postings</span><strong>{overview.data?.jobs.toLocaleString() ?? (overview.error ? 'Unavailable' : 'Loading…')}</strong><span class="hint">{latest ? 'Latest import: ' + latest.status : runs.error ? 'Import status unavailable' : runs.data ? 'No imports recorded' : 'Loading latest import…'}</span></a>
		<a class="card metric" href="/admin/advisor"><span class="hint">Advisor knowledge index</span><strong>{advisor.data?.index_state.replaceAll('_', ' ') || (advisor.error ? 'Unavailable' : 'Loading…')}</strong><span class="hint">{advisor.data ? advisor.data.enabled_providers.length + ' configured providers enabled' : 'Advisor Operations'}</span></a>
		<a class="card metric" href="/admin/community"><span class="hint">Community topics</span><strong>{topics?.toLocaleString() ?? (overview.error ? 'Unavailable' : 'Loading…')}</strong><span class="hint">Review activity and moderation</span></a>
	</div>
	<div class="grid grid-2">
		<section class="card">
			<div class="card-head"><h2>Service health</h2><button class="btn btn-sm" onclick={health.reload} disabled={health.loading}>Refresh</button></div>
			<DataState res={health} height={125}>
				{#snippet children(data)}
					<dl class="status-list">
						{#each Object.entries(data.checks) as [name, status] (name)}
							<div><dt>{name === 'postgres' ? 'Database' : name}</dt><dd><span class="badge {status.ok ? 'badge-ok' : 'badge-bad'}">{status.ok ? 'Healthy' : 'Unavailable'}</span></dd></div>
						{/each}
					</dl>
				{/snippet}
			</DataState>
		</section>
		<section class="card">
			<div class="card-head"><h2>Recent admin activity</h2><a href="/admin/audit">View audit log</a></div>
			<DataState res={audit} height={125}>
				{#snippet children(entries)}
					{#if entries.length}
						<ul class="activity">
							{#each entries as entry (entry.id)}<li><strong>{entry.action}</strong><span class="hint">{formatDateTime(entry.created_at)}</span></li>{/each}
						</ul>
					{:else}<p class="hint">No admin activity recorded.</p>{/if}
				{/snippet}
			</DataState>
		</section>
	</div>
</div>

<style>
	.metric { display: grid; align-content: start; gap: 5px; min-width: 0; text-decoration: none; color: inherit; }
	.metric:hover { border-color: var(--color-primary); }
	.metric strong { font-size: 1.35rem; overflow-wrap: anywhere; }
	.status-list, .activity { list-style: none; margin: 0; padding: 0; }
	.status-list div, .activity li { display: flex; justify-content: space-between; flex-wrap: wrap; align-items: center; gap: 8px; padding-block: 9px; border-top: 1px solid var(--color-border); }
	.status-list dt { text-transform: capitalize; }
	.status-list dd { margin: 0; }
	.activity strong { overflow-wrap: anywhere; }
</style>
