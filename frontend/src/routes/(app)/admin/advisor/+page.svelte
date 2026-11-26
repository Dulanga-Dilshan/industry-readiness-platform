<script lang="ts">
	import { api } from '$lib/api';
	import { ApiError } from '$lib/errors';
	import { resource } from '$lib/resource.svelte';
	import DataState from '$lib/components/DataState.svelte';
	import { Activity, Database } from '@lucide/svelte';

	// The advisor admin payloads are only partly specified, so known fields get proper UI and the rest is shown raw.
	type Obj = Record<string, any>;
	const status = resource((s) => api<Obj>('/admin/advisor/status', { signal: s }));
	const model = resource((s) => api<Obj>('/admin/advisor/model', { signal: s }));
	const providers = resource((s) => api<Obj[] | { providers: Obj[] }>('/admin/advisor/providers', { signal: s }));
	let since = $state(0);
	const usage = resource((s) => api<Obj>('/admin/advisor/usage', { query: { since_seconds: since }, signal: s }));

	const list = (p: Obj[] | { providers: Obj[] }) => (Array.isArray(p) ? p : (p.providers ?? []));
	const rowsOf = (u: Obj): Obj[] => (Array.isArray(u) ? u : (u.rows ?? u.usage ?? u.items ?? []));

	let msg = $state<{ kind: 'ok' | 'error'; text: string } | null>(null);
	let busy = $state<'probe' | 'reindex' | ''>('');
	let probe = $state<Obj[] | null>(null);

	async function act(fn: () => Promise<void>, okText: string) {
		msg = null;
		try { await fn(); msg = { kind: 'ok', text: okText }; }
		catch (e) { msg = { kind: 'error', text: e instanceof ApiError ? e.message : 'Request failed' }; }
		finally { busy = ''; }
	}
	const toggle = (p: Obj, field: 'enabled' | 'personal_data_ok') =>
		act(async () => {
			await api('/admin/advisor/model', { method: 'PUT', body: { provider: p.name, [field]: !p[field] } });
			providers.reload(); model.reload(); status.reload();
		}, `${p.name} updated`);
	const runProbe = () => { busy = 'probe'; probe = null; return act(async () => { const r = await api<Obj>('/admin/advisor/probe', { method: 'POST', body: {} }); probe = r.entries ?? []; }, 'Probe finished'); };
	const reindex = () => { if (!confirm('Rebuild the knowledge-base index? This can take up to 5 minutes.')) return; busy = 'reindex'; return act(async () => { await api('/admin/advisor/reindex', { method: 'POST', body: {} }); status.reload(); }, 'Reindex finished'); };
</script>

<svelte:head><title>Admin · Advisor</title></svelte:head>

{#if msg}<div class="alert" class:alert-error={msg.kind === 'error'} role="status" style="margin-bottom:var(--space-4)">{msg.text}</div>{/if}

<div class="stack" style="gap:var(--space-5)">
	<section class="card">
		<div class="card-head">
			<h2>Status</h2>
			<div class="row">
				<button class="btn btn-sm" onclick={runProbe} disabled={busy !== ''}><Activity size={14} aria-hidden="true" /> {busy === 'probe' ? 'Probing… (up to 2 min)' : 'Probe providers'}</button>
				<button class="btn btn-sm" onclick={reindex} disabled={busy !== ''}><Database size={14} aria-hidden="true" /> {busy === 'reindex' ? 'Reindexing… (up to 5 min)' : 'Reindex'}</button>
			</div>
		</div>
		<DataState res={status} height={80}>
			{#snippet children(s)}<pre class="raw">{JSON.stringify(s, null, 2)}</pre>{/snippet}
		</DataState>
		{#if probe}
			<div class="table-wrap" style="margin-top:var(--space-3)"><table>
				<thead><tr><th>Provider</th><th>Streaming</th><th>Tools</th><th>Error</th></tr></thead>
				<tbody>{#each probe as p (p.name)}<tr><td>{p.name}</td><td>{p.streaming_ok ? 'ok' : 'fail'}</td><td>{p.tools_ok ? 'ok' : 'fail'}</td><td class="small">{p.error ?? '—'}</td></tr>{/each}</tbody>
			</table></div>
		{/if}
	</section>

	<section class="card">
		<div class="card-head"><h2>Providers</h2></div>
		<DataState res={providers}>
			{#snippet children(p)}
				<div class="table-wrap"><table>
					<thead><tr><th>Name</th><th>Model</th><th>Enabled</th><th>Personal data OK</th><th>State</th></tr></thead>
					<tbody>
						{#each list(p) as r (r.name)}
							<tr>
								<td><strong>{r.name}</strong><div class="hint">{r.kind}</div></td>
								<td class="small mono">{r.model}</td>
								<td><input type="checkbox" checked={r.enabled} aria-label="Enable {r.name}" onchange={() => toggle(r, 'enabled')} /></td>
								<td><input type="checkbox" checked={r.personal_data_ok} aria-label="{r.name} may receive personal data" onchange={() => toggle(r, 'personal_data_ok')} /></td>
								<td class="small">{#if r.cooling_down}<span class="badge badge-warn">cooling {r.cooldown_seconds}s</span>{:else if r.disabled_reason}<span class="badge badge-bad">{r.disabled_reason}</span>{:else}<span class="badge badge-ok">ready</span>{/if}</td>
							</tr>
						{/each}
					</tbody>
				</table></div>
			{/snippet}
		</DataState>
	</section>

	<section class="card">
		<div class="card-head"><h2>Model order per tier</h2><span class="hint">Reordering UI comes once we've seen the real payload</span></div>
		<DataState res={model} height={80}>
			{#snippet children(m)}<pre class="raw">{JSON.stringify(m, null, 2)}</pre>{/snippet}
		</DataState>
	</section>

	<section class="card">
		<div class="card-head">
			<h2>Usage</h2>
			<div class="segmented" role="group" aria-label="Usage window">
				{#each [[3600, '1h'], [86400, '24h'], [604800, '7d'], [0, 'All']] as [v, l] (v)}
					<button aria-pressed={since === v} onclick={() => (since = v as number)}>{l}</button>
				{/each}
			</div>
		</div>
		<DataState res={usage}>
			{#snippet children(u)}
				{@const rows = rowsOf(u)}
				{#if rows.length}
					<div class="table-wrap"><table>
						<thead><tr><th>Provider</th><th>Agent</th><th>Requests</th><th>Tokens in</th><th>Tokens out</th><th>Errors</th><th>Avg latency</th></tr></thead>
						<tbody>{#each rows as r, i (i)}<tr><td>{r.provider}</td><td>{r.agent}</td><td>{r.requests}</td><td>{r.tokens_in}</td><td>{r.tokens_out}</td><td>{r.errors}</td><td>{Math.round(r.avg_latency_ms ?? 0)} ms</td></tr>{/each}</tbody>
					</table></div>
				{:else}<div class="empty">No usage in this window.</div>{/if}
				{#if u.reroutes !== undefined}<p class="small muted" style="margin-top:8px">Reroutes: <code>{JSON.stringify(u.reroutes)}</code></p>{/if}
			{/snippet}
		</DataState>
	</section>
</div>

<style>
	.raw { margin: 0; padding: var(--space-3); background: var(--color-muted); border-radius: 8px; overflow-x: auto; max-height: 260px; }
</style>
