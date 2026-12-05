<script lang="ts">
	import { api } from '$lib/api';
	import { formatDateTime } from '$lib/format';
	import { resource } from '$lib/resource.svelte';
	import type { AuditRow } from '$lib/types';
	import DataState from '$lib/components/DataState.svelte';

	const LIMIT = 50;
	let offset = $state(0);
	let draft = $state('');
	let q = $state('');
	const rows = resource((signal) => api<AuditRow[]>('/admin/audit', { query: { limit: LIMIT, offset, q }, signal }));
	function search(event: SubmitEvent) {
		event.preventDefault();
		offset = 0;
		q = draft.trim();
	}
	const json = (v: unknown) => (v == null ? '—' : JSON.stringify(v));
</script>

<svelte:head><title>Admin · Audit log</title></svelte:head>

<section class="card" style="padding:0">
	<form class="row wrap audit-toolbar" onsubmit={search}>
		<input class="input" type="search" aria-label="Search audit log" placeholder="Search by action, target or actor ID" maxlength={120} bind:value={draft} />
		<button class="btn btn-primary">Search</button>
		{#if q || draft}<button type="button" class="btn" onclick={() => { draft = q = ''; offset = 0; }}>Clear</button>{/if}
	</form>
	<DataState res={rows} height={300}>
		{#snippet children(list)}
			{#if !list.length}<div class="empty">{q ? 'No matching audit entries.' : 'No audit entries on this page.'}</div>{:else}
				<div class="table-wrap"><table>
						<thead><tr><th>When</th><th>Action</th><th>Target</th><th>Actor</th><th>Details</th></tr></thead>
					<tbody>
						{#each list as r (r.id)}
							<tr>
								<td class="small" style="white-space:nowrap">{formatDateTime(r.created_at)}</td>
								<td><span class="badge">{r.action}</span></td>
								<td class="small">{r.target ?? '—'}</td>
									<td class="small">{r.user_id ?? 'System'}</td>
									<td><details><summary>Changes</summary><dl><dt>Before</dt><dd><code>{json(r.before)}</code></dd><dt>After</dt><dd><code>{json(r.after)}</code></dd></dl></details></td>
							</tr>
						{/each}
					</tbody>
				</table></div>
			{/if}
			<div class="row" style="padding:var(--space-3) var(--space-4);border-top:1px solid var(--color-border)">
				<span class="spacer"></span>
				<button class="btn btn-sm" disabled={rows.loading || offset === 0} onclick={() => (offset = Math.max(0, offset - LIMIT))}>Newer</button>
				<button class="btn btn-sm" disabled={rows.loading || list.length < LIMIT} onclick={() => (offset += LIMIT)}>Older</button>
			</div>
		{/snippet}
	</DataState>
</section>

<style>
	.audit-toolbar { padding: var(--space-4); }
	.audit-toolbar input { flex: 1 1 220px; max-width: 420px; }
	details { max-width: 320px; overflow-wrap: anywhere; }
	summary { cursor: pointer; }
	dd { margin: 0 0 8px; }
</style>
