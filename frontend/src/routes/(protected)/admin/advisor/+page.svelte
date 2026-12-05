<script lang="ts">
	import { api, ApiError } from '$lib/api';
	import { resource } from '$lib/resource.svelte';
	import DataState from '$lib/components/DataState.svelte';
	import { Activity, ArrowDown, ArrowUp, Database } from '@lucide/svelte';

	interface Status { index_state: string; kb_chunks: number; embedding_model: string; curriculum_status: string; enabled_providers: string[] }
	interface Provider {
		name: string; model: string; kind: string; enabled: boolean; personal_data_ok: boolean;
		cooling_down: boolean; cooldown_seconds: number; disabled_reason: string; model_installed?: boolean; enabled_managed?: boolean;
		pull_state?: 'pulling' | 'failed' | '';
	}
	interface Probe { name: string; streaming_ok: boolean; tools_ok: boolean; error: string }
	interface Tier { tier: string; providers: string[] }
	interface Usage { rows: { provider: string; agent: string; requests: string; tokens_in: string; tokens_out: string; errors: string; avg_latency_ms: number }[]; reroutes: string }
	const status = resource((signal) => api<Status>('/admin/advisor/status', { signal }));
	const model = resource((signal) => api<{ tiers: Tier[] }>('/admin/advisor/model', { signal }));
	const providers = resource((signal) => api<{ providers: Provider[] }>('/admin/advisor/providers', { signal }));
	let since = $state(0);
	const usage = resource((signal) => api<Usage>('/admin/advisor/usage', { query: { since_seconds: since }, signal }));
	const windows = [{ value: 3600, label: '1h' }, { value: 86400, label: '24h' }, { value: 604800, label: '7d' }, { value: 0, label: 'All' }];

	let feedback = $state<{ text: string; error?: boolean }>();
	let busy = $state('');
	let probes = $state<Record<string, Probe>>({});
	const pendingOllama = $derived(providers.data?.providers.some((provider) =>
		provider.kind === 'ollama' && provider.enabled && provider.model_installed !== true && provider.pull_state !== 'failed'
	) ?? false);
	$effect(() => {
		if (!pendingOllama) return;
		const interval = setInterval(providers.reload, 8000);
		return () => clearInterval(interval);
	});
	const reloadModel = () => { model.reload(); providers.reload(); status.reload(); };
	function providerState(provider: Provider, probe?: Probe) {
		if (!provider.enabled) return { label: 'Disabled', tone: '' };
		if (provider.pull_state === 'pulling') return { label: 'Pulling model…', tone: 'badge-warn' };
		if (provider.pull_state === 'failed') return { label: 'Pull failed', tone: 'badge-bad' };
		if (provider.disabled_reason) return { label: provider.disabled_reason, tone: 'badge-bad' };
		if (provider.cooling_down) return { label: 'Cooldown · ' + Math.ceil(provider.cooldown_seconds) + 's', tone: 'badge-warn' };
		if (provider.model_installed === false) return { label: 'Unavailable', tone: 'badge-bad' };
		if (!probe) return { label: 'Unverified', tone: '' };
		return probe.streaming_ok ? { label: 'Streaming verified', tone: 'badge-ok' } : { label: 'Probe failed', tone: 'badge-bad' };
	}

	async function act(action: string, run: () => Promise<void>, message: string) {
		if (busy) return;
		busy = action;
		feedback = undefined;
		try {
			await run();
			feedback = { text: message };
		} catch (err) {
			feedback = { text: err instanceof ApiError ? err.message : 'Request failed.', error: true };
		} finally {
			busy = '';
		}
	}

	function toggle(provider: Provider, field: 'enabled' | 'personal_data_ok', event: Event) {
		const control = event.currentTarget as HTMLInputElement;
		const value = control.checked;
		control.checked = provider[field];
		if (field === 'personal_data_ok' && value && provider.kind !== 'ollama'
			&& !confirm('Allow this external provider to receive personal data, including CV comparison requests?')) return;
		return act('update', async () => {
			await api('/admin/advisor/model', { method: 'PUT', body: { provider: provider.name, [field]: value } });
			if (field === 'enabled') delete probes[provider.name];
			reloadModel();
		}, provider.name + ' updated.');
	}

	function move(tier: Tier, index: number, step: number) {
		const target = index + step;
		const order = [...tier.providers];
		if (target < 0 || target >= order.length) return;
		[order[index], order[target]] = [order[target], order[index]];
		return act('update', async () => {
			await api('/admin/advisor/model', { method: 'PUT', body: { tier: tier.tier, order } });
			model.reload();
		}, 'Model order updated.');
	}

	function probeProviders() {
		return act('probe', async () => {
			const result = await api<{ entries: Probe[] }>('/admin/advisor/probe', { body: {} });
			probes = Object.fromEntries(result.entries.map((entry) => [entry.name, entry]));
			providers.reload();
		}, 'Provider probe finished.');
	}

	function reindex() {
		if (!confirm('Rebuild the Advisor knowledge index?')) return;
		return act('reindex', async () => {
			const result = await api<{ ok: boolean; message: string }>('/admin/advisor/reindex', { method: 'POST' });
			if (!result.ok) throw new ApiError(503, 'reindex_failed', 'The knowledge index could not be rebuilt.');
			status.reload();
		}, 'Knowledge index rebuilt.');
	}
</script>

<svelte:head><title>Advisor Operations · Platform Admin</title></svelte:head>

<div class="stack">
	{#if feedback}<p class="alert" class:alert-error={feedback.error} role="status">{feedback.text}</p>{/if}
	<section class="card">
		<div class="card-head row wrap">
			<h2>Knowledge index</h2>
			<button class="btn btn-sm" onclick={reindex} disabled={!!busy}><Database size={15} aria-hidden="true" /> {busy === 'reindex' ? 'Rebuilding…' : 'Rebuild index'}</button>
		</div>
		<DataState res={status} height={62}>
			{#snippet children(data)}
				<dl class="index-details">
					<div><dt>State</dt><dd>{data.index_state.replaceAll('_', ' ') || 'Unknown'}</dd></div>
					<div><dt>Indexed chunks</dt><dd>{data.kb_chunks.toLocaleString()}</dd></div>
					<div><dt>Embedding model</dt><dd>{data.embedding_model || 'Unknown'}</dd></div>
					<div><dt>Curriculum</dt><dd>{data.curriculum_status || 'Unknown'}</dd></div>
				</dl>
			{/snippet}
		</DataState>
	</section>

	<section class="card">
		<div class="card-head row wrap">
			<h2>Providers</h2>
			<div class="row wrap">
				<button class="btn btn-sm" onclick={providers.reload} disabled={providers.loading || !!busy}>Refresh inventory</button>
				<button class="btn btn-sm btn-primary" onclick={probeProviders} disabled={!!busy}><Activity size={15} aria-hidden="true" /> {busy === 'probe' ? 'Probing…' : 'Probe enabled providers'}</button>
			</div>
		</div>
		<p class="hint provider-note">Chat models and web search are listed together. Ollama model selection is managed in <code>ollama-models.env</code>.</p>
		<DataState res={providers} height={180}>
			{#snippet children(data)}
				{@const models = data.providers.filter((provider) => provider.kind !== 'web_search')}
				{@const search = data.providers.filter((provider) => provider.kind === 'web_search')}
				{#if data.providers.length}
					<div class="table-wrap"><table>
						<thead><tr><th>Provider</th><th>Model or purpose</th><th>Enabled</th><th>Personal data</th><th>Availability</th></tr></thead>
						<tbody>
						{#each search as provider (provider.name)}
							<tr>
								<td><strong class="search-provider">{provider.name}</strong><div class="hint">Web search</div></td>
								<td>Search API</td><td>{provider.enabled ? 'Yes' : 'No'}</td><td>—</td>
								<td><span class="badge" class:badge-warn={provider.cooling_down || !provider.enabled}>
									{provider.cooling_down ? 'Cooldown · ' + Math.ceil(provider.cooldown_seconds) + 's' : provider.enabled ? 'Configured' : provider.disabled_reason || 'Disabled'}
								</span></td>
							</tr>
						{/each}
						{#each models as provider (provider.name)}
							{@const probe = probes[provider.name]}
							{@const state = providerState(provider, probe)}
							<tr>
								<td><strong>{provider.name}</strong><div class="hint">{provider.kind}</div></td>
								<td class="small"><code>{provider.model}</code>
									{#if provider.kind === 'ollama' && provider.pull_state !== 'pulling'}
										<div><span class="badge" class:badge-warn={provider.model_installed !== true}>{provider.model_installed === true ? 'Installed' : provider.model_installed === false ? 'Not installed' : 'Inventory unavailable'}</span></div>
									{/if}
								</td>
								<td>
									{#if provider.enabled_managed}
										<span>{provider.enabled ? 'Yes' : 'No'}</span><div class="hint">Compose config</div>
									{:else}
										<input type="checkbox" checked={provider.enabled} aria-label={'Enable ' + provider.name} disabled={!!busy || providers.loading} onchange={(event) => toggle(provider, 'enabled', event)} />
									{/if}
								</td>
								<td><input type="checkbox" checked={provider.personal_data_ok} aria-label={'Allow personal data for ' + provider.name} disabled={!!busy || providers.loading} onchange={(event) => toggle(provider, 'personal_data_ok', event)} /></td>
								<td><span class={'badge ' + state.tone}>{state.label}</span>
									{#if provider.enabled && probe?.streaming_ok}<div class="hint">{probe.tools_ok ? 'Tool calls verified' : 'Tool calls unverified'}</div>{/if}
									{#if provider.enabled && probe?.error}<div class="hint probe-error">{probe.error}</div>{/if}
									{#if provider.pull_state === 'failed'}<div class="hint">Check the Ollama container logs.</div>{/if}
								</td>
							</tr>
						{/each}</tbody>
					</table></div>
					{#if !search.length}<p class="hint">The connected Advisor did not report any web search providers.</p>{/if}
				{:else}<p class="hint">No providers configured.</p>{/if}
			{/snippet}
		</DataState>
	</section>

	<section class="card">
		<div class="card-head"><h2>Model order by tier</h2></div>
		<DataState res={model} height={80}>
			{#snippet children(data)}
				<div class="grid grid-2">
					{#each data.tiers as tier (tier.tier)}
						<div class="tier"><h3>{tier.tier}</h3>
							{#if tier.providers.length}
								<ol>{#each tier.providers as name, index (name)}
									<li><div class="row"><span>{name}</span><span class="spacer"></span>
										<button class="btn btn-icon btn-sm" aria-label={'Move ' + name + ' up in ' + tier.tier} onclick={() => move(tier, index, -1)} disabled={index === 0 || !!busy || model.loading}><ArrowUp size={15} aria-hidden="true" /></button>
										<button class="btn btn-icon btn-sm" aria-label={'Move ' + name + ' down in ' + tier.tier} onclick={() => move(tier, index, 1)} disabled={index === tier.providers.length - 1 || !!busy || model.loading}><ArrowDown size={15} aria-hidden="true" /></button>
									</div></li>
								{/each}</ol>
							{:else}<p class="hint">No providers assigned.</p>{/if}
						</div>
					{/each}
				</div>
			{/snippet}
		</DataState>
	</section>

	<section class="card">
		<div class="card-head row wrap">
			<h2>Usage</h2>
			<div class="segmented" role="group" aria-label="Usage window">
				{#each windows as window (window.value)}<button aria-pressed={since === window.value} onclick={() => (since = window.value)}>{window.label}</button>{/each}
			</div>
		</div>
		<DataState res={usage} height={100}>
			{#snippet children(data)}
				{#if data.reroutes !== undefined}<p class="hint">Reroutes: {data.reroutes}</p>{/if}
				{#if data.rows.length}
					<div class="table-wrap"><table>
						<thead><tr><th>Provider</th><th>Agent</th><th>Requests</th><th>Tokens in</th><th>Tokens out</th><th>Errors</th><th>Avg latency</th></tr></thead>
						<tbody>{#each data.rows as row, i (i)}
							<tr><td>{row.provider}</td><td>{row.agent}</td><td>{row.requests}</td><td>{row.tokens_in}</td><td>{row.tokens_out}</td><td>{row.errors}</td><td>{Math.round(row.avg_latency_ms)} ms</td></tr>
						{/each}</tbody>
					</table></div>
				{:else}<p class="hint">No usage in this window.</p>{/if}
			{/snippet}
		</DataState>
	</section>
</div>

<style>
	.index-details { display: flex; flex-wrap: wrap; gap: var(--space-3) var(--space-5); margin: 0; }
	.index-details dt { font-size: 0.8125rem; color: var(--color-muted-foreground); }
	.index-details dd { margin: 0; font-weight: 600; }
	.provider-note { margin-bottom: var(--space-3); }
	.probe-error { max-width: 260px; overflow-wrap: anywhere; }
	.search-provider { text-transform: capitalize; }
	.tier { padding: var(--space-3); border: 1px solid var(--color-border); border-radius: 8px; }
	.tier ol { margin: 6px 0 0; padding-left: 22px; }
	.tier li + li { margin-top: 5px; }
	.tier .row { gap: 5px; overflow-wrap: anywhere; }
</style>
