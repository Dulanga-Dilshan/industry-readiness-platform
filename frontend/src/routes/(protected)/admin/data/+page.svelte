<script lang="ts">
	import { api } from '$lib/api';
	import { ApiError } from '$lib/errors';
	import { formatDateTime } from '$lib/format';
	import { resource } from '$lib/resource.svelte';
	import type { AdminOverview, IngestRun, SettingsResponse } from '$lib/types';
	import DataState from '$lib/components/DataState.svelte';
	import { Play } from '@lucide/svelte';

	const settings = resource((signal) => api<SettingsResponse>('/admin/settings', { signal }));
	const runs = resource((signal) => api<IngestRun[]>('/admin/ingest/runs', { query: { limit: 20 }, signal }));
	const overview = resource((signal) => api<AdminOverview>('/admin/overview', { signal }));

	let form = $state<Record<string, number | boolean>>({});
	let loadedFrom: SettingsResponse | undefined;
	$effect(() => {
		if (settings.data && settings.data !== loadedFrom) {
			loadedFrom = settings.data;
			form = { ...settings.data.settings };
		}
	});

	let msg = $state<{ kind: 'ok' | 'error'; text: string } | null>(null);
	let saving = $state(false);
	let starting = $state(false);

	const dirty = $derived(settings.data ? Object.keys(form).filter((k) => form[k] !== settings.data!.settings[k]) : []);

	async function save() {
		saving = true; msg = null;
		try {
			const changed = Object.fromEntries(dirty.map((k) => [k, form[k]]));
			await api('/admin/settings', { method: 'PUT', body: { settings: changed } });
			msg = { kind: 'ok', text: 'Settings saved. They take effect within a minute.' };
			settings.reload();
		} catch (e) { msg = { kind: 'error', text: e instanceof ApiError ? e.message : 'Save failed' }; }
		finally { saving = false; }
	}

	async function runNow() {
		starting = true; msg = null;
		try {
			await api('/admin/ingest/run', { method: 'POST', body: undefined });
			msg = { kind: 'ok', text: 'Ingest queued.' };
			runs.reload();
		} catch (e) {
			msg = { kind: 'error', text: e instanceof ApiError && e.code === 'ingest_running' ? 'A run is already in progress.' : e instanceof ApiError ? e.message : 'Could not start' };
		} finally { starting = false; }
	}

	// poll while a run is active
	const active = $derived(runs.data?.some((r) => r.status === 'running') ?? false);
	$effect(() => {
		if (!active) return;
		const t = setInterval(() => runs.reload(), 4000);
		return () => clearInterval(t);
	});

	const badge = (s: string) => (s === 'success' ? 'badge-ok' : s === 'failed' ? 'badge-bad' : s === 'partial' ? 'badge-warn' : '');
</script>

<svelte:head><title>Admin · Data</title></svelte:head>

{#if msg}<div class="alert" class:alert-error={msg.kind === 'error'} role="status" style="margin-bottom:var(--space-4)">{msg.text}</div>{/if}

<div class="stack" style="gap:var(--space-5)">
	<section class="card">
		<h2>Current job inventory</h2>
		<DataState res={overview} height={30}>
			{#snippet children(data)}<p>{data.jobs.toLocaleString()} stored job postings</p>{/snippet}
		</DataState>
	</section>
	<section class="card">
		<div class="card-head"><h2>Settings</h2></div>
		<DataState res={settings}>
			{#snippet children(d)}
				<form class="stack" onsubmit={(e) => { e.preventDefault(); save(); }}>
					<div class="grid grid-2">
						{#each Object.entries(d.specs) as [key, spec] (key)}
							<div class="field">
								{#if spec.type === 'bool' || spec.type === 'boolean'}
									<label class="row"><input type="checkbox" checked={!!form[key]} onchange={(e) => (form[key] = e.currentTarget.checked)} /> <span class="mono">{key}</span></label>
								{:else}
									<label for={key}><span class="mono">{key}</span></label>
									<input id={key} class="input" type="number" min={spec.min ?? undefined} max={spec.max ?? undefined} value={form[key] as number}
										oninput={(e) => (form[key] = e.currentTarget.valueAsNumber)} />
								{/if}
								<span class="hint">{spec.description}{spec.min !== null && spec.max !== null ? ` (${spec.min}–${spec.max})` : ''}</span>
							</div>
						{/each}
					</div>
					<div><button class="btn btn-primary" disabled={!dirty.length || saving}>{saving ? 'Saving…' : 'Save changes'}</button></div>
				</form>
			{/snippet}
		</DataState>
	</section>

	<section class="card">
		<div class="card-head">
			<h2>Ingest runs</h2>
			<button class="btn btn-primary btn-sm" onclick={runNow} disabled={starting || active}><Play size={14} aria-hidden="true" /> {active ? 'Running…' : 'Run now'}</button>
		</div>
		<DataState res={runs}>
			{#snippet children(rows)}
				{#if !rows.length}<div class="empty">No runs yet.</div>{:else}
					<div class="table-wrap"><table>
						<thead><tr><th>Started</th><th>Status</th><th>By</th><th>Total</th><th>New</th><th>Sources</th><th>Errors</th></tr></thead>
						<tbody>
							{#each rows as r (r.id)}
								<tr>
									<td class="small">{formatDateTime(r.started_at)}</td>
									<td><span class="badge {badge(r.status)}">{r.status}</span></td>
									<td class="small">{r.triggered_by}</td>
									<td>{r.total}</td><td>{r.new_jobs}</td>
									<td class="small mono">{Object.entries(r.per_source_counts ?? {}).map(([k, v]) => `${k}:${v}`).join(' ') || '—'}</td>
									<td class="small">{Object.entries(r.errors ?? {}).map(([k, v]) => `${k}: ${v}`).join('; ') || '—'}</td>
								</tr>
							{/each}
						</tbody>
					</table></div>
				{/if}
			{/snippet}
		</DataState>
	</section>
</div>
