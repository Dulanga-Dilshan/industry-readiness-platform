<script lang="ts">
	import { api } from '$lib/api';
	import { formatDateTime } from '$lib/format';
	import { resource } from '$lib/resource.svelte';
	import type { AuditRow } from '$lib/types';
	import DataState from '$lib/components/DataState.svelte';

	const LIMIT = 50;
	let offset = $state(0);
	const rows = resource((signal) => api<AuditRow[]>('/admin/audit', { query: { limit: LIMIT, offset }, signal }));
	const json = (v: unknown) => (v == null ? '—' : JSON.stringify(v));
</script>

<svelte:head><title>Admin · Audit log</title></svelte:head>

<section class="card" style="padding:0">
	<DataState res={rows} height={300}>
		{#snippet children(list)}
			{#if !list.length}<div class="empty">No entries.</div>{:else}
				<div class="table-wrap"><table>
					<thead><tr><th>When</th><th>Action</th><th>Target</th><th>Before</th><th>After</th></tr></thead>
					<tbody>
						{#each list as r (r.id)}
							<tr>
								<td class="small" style="white-space:nowrap">{formatDateTime(r.created_at)}</td>
								<td><span class="badge">{r.action}</span></td>
								<td class="small">{r.target ?? '—'}</td>
								<td><code>{json(r.before)}</code></td><td><code>{json(r.after)}</code></td>
							</tr>
						{/each}
					</tbody>
				</table></div>
			{/if}
			<div class="row" style="padding:var(--space-3) var(--space-4);border-top:1px solid var(--color-border)">
				<span class="spacer"></span>
				<button class="btn btn-sm" disabled={offset === 0} onclick={() => (offset = Math.max(0, offset - LIMIT))}>Newer</button>
				<button class="btn btn-sm" disabled={list.length < LIMIT} onclick={() => (offset += LIMIT)}>Older</button>
			</div>
		{/snippet}
	</DataState>
</section>
