<script lang="ts">
	import { api } from '$lib/api';
	import { auth } from '$lib/auth.svelte';
	import { needsLogin } from '$lib/errors';
	import { resource } from '$lib/resource.svelte';
	import { profileStore } from '$lib/profile.svelte';
	import { formatDate, isStale } from '$lib/format';
	import { CLUSTERS, WINDOWS, type ClusterDemand, type ClusterName, type DemandTrend, type TopSkills, type Window } from '$lib/types';
	import Chart from '$lib/components/Chart.svelte';
	import DataState from '$lib/components/DataState.svelte';
	import { ArrowRight, Briefcase, ChartNoAxesColumnIncreasing, Layers, Lock, TrendingUp, TriangleAlert } from '@lucide/svelte';

	const CLUSTER_COLOR = Object.fromEntries(CLUSTERS.map((c, i) => [c, `var(--c${i + 1})`]));

	let win = $state<Window>('30d');
	let selectedCluster = $state<ClusterName | '' | null>(null);
	const cluster = $derived(selectedCluster ?? profileStore.data?.target_cluster ?? '');
	let trendSkill = $state('');

	const demand = resource((signal) => {
		void auth.user;
		return api<ClusterDemand>('/analytics/cluster-demand', { query: { window: win }, signal });
	});
	const skills = resource((signal) => {
		void auth.user;
		return api<TopSkills>('/analytics/top-skills', { query: { cluster, window: win, limit: 15 }, signal });
	});
	const trend = resource((signal) => {
		void auth.user;
		return cluster || trendSkill
			? api<DemandTrend>('/analytics/demand-trend', { query: { cluster, skill: trendSkill, window: win }, signal })
			: undefined;
	});

	const mySkills = $derived(new Set((profileStore.data?.self_assessed_skills ?? []).map((s) => s.toLowerCase())));
	const asOf = $derived(demand.data?.as_of ?? skills.data?.as_of);
	const locked = $derived(!auth.user && (needsLogin(demand.error) || needsLogin(skills.error)));
	const total = $derived(demand.data?.items.reduce((sum, item) => sum + item.count, 0));
	const leader = $derived(demand.data?.items.reduce<ClusterDemand['items'][number] | undefined>(
		(top, item) => !top || item.count > top.count ? item : top, undefined
	));

	// a skill chosen for the trend only makes sense for the list it came from
	$effect(() => {
		void cluster;
		void win;
		trendSkill = '';
	});
</script>

<svelte:head><title>Market performance · Industry Readiness</title></svelte:head>

<main class="page">
	<header class="page-head">
		<div>
			<h1>Market performance</h1>
			<p>Track IT hiring demand and see which skills employers ask for.</p>
		</div>
		<a class="btn btn-outline" href="/jobs">Browse jobs <ArrowRight size={16} aria-hidden="true" /></a>
	</header>

	{#if locked}
		<section class="card empty access">
			<span class="icon"><Lock size={22} aria-hidden="true" /></span>
			<h2>Log in to see market data</h2>
			<p>See live demand by career cluster, the most requested skills, and how demand changes over time.</p>
			<a class="btn btn-primary" href="/login?next=%2Fmarket-performance">Log in</a>
		</section>
	{:else}
		<div class="card filters">
			<div class="field">
				<label for="cluster">Focus cluster</label>
				<select id="cluster" class="input" value={cluster} onchange={(e) => (selectedCluster = e.currentTarget.value as ClusterName | '')}>
					<option value="">All clusters</option>
					{#each CLUSTERS as c (c)}<option value={c}>{c}</option>{/each}
				</select>
			</div>
			<div class="field">
				<span class="label" id="window-label">Time window</span>
				<div class="segmented windows" role="group" aria-labelledby="window-label">
					{#each WINDOWS as w (w.value)}
						<button aria-pressed={win === w.value} onclick={() => (win = w.value)}>{w.label}</button>
					{/each}
				</div>
			</div>
			{#if asOf}<p class="hint updated">Data as of <time datetime={asOf}>{formatDate(asOf)}</time></p>{/if}
		</div>

		{#if isStale(asOf)}
			<div class="alert alert-warn row" style="margin-bottom:var(--space-4)" role="status">
				<TriangleAlert size={16} aria-hidden="true" /> This data is more than 48 hours old; a refresh may be in progress.
			</div>
		{/if}

		{#if demand.data || skills.data}
			<div class="grid grid-3 summary">
				<div class="card stat">
					<span class="icon"><Briefcase size={19} aria-hidden="true" /></span>
					<div><p class="hint">Job postings across clusters</p><strong>{total?.toLocaleString() ?? '—'}</strong></div>
				</div>
				<div class="card stat">
					<span class="icon"><Layers size={19} aria-hidden="true" /></span>
					<div><p class="hint">Leading cluster</p><strong>{leader && leader.count > 0 ? leader.cluster : '—'}</strong></div>
				</div>
				<div class="card stat">
					<span class="icon"><TrendingUp size={19} aria-hidden="true" /></span>
					<div><p class="hint">Most requested skill</p><strong>{skills.data?.items[0]?.skill ?? '—'}</strong>{#if cluster}<p class="hint">{cluster}</p>{/if}</div>
				</div>
			</div>
		{/if}

		<div class="grid grid-2">
			<section class="card chart-card cluster-card">
				<div class="card-head"><div><h2>Demand by cluster</h2><p class="hint">Job postings across all career clusters</p></div></div>
				<div class="cluster-chart">
					<DataState res={demand} height={240}>
						{#snippet children(d)}
							{@const maxCount = Math.max(1, ...d.items.map((item) => item.count))}
							{#if d.items.length}
								<ul class="cluster-bars" aria-label="Job postings by cluster">
									{#each d.items as item (item.cluster)}
										<li>
											<div class="cluster-row">
												<span class="cluster-name">{item.cluster}</span>
												<span class="cluster-value">{item.count.toLocaleString()} <span class="sr-only">postings,</span> <span class="hint">{item.share_pct.toFixed(1)}%</span></span>
											</div>
											<div class="cluster-track" aria-hidden="true">
												<div class="cluster-fill" style:width={`${item.count / maxCount * 100}%`} style:background={CLUSTER_COLOR[item.cluster] ?? 'var(--color-primary)'}></div>
											</div>
										</li>
									{/each}
								</ul>
							{:else}
								<p class="empty">No postings in this time window.</p>
							{/if}
						{/snippet}
					</DataState>
				</div>
			</section>

			<section class="card chart-card">
				<div class="card-head">
					<div><h2>Top skills</h2><p class="hint">Job postings requesting each skill{cluster ? ` in ${cluster}` : ''}</p></div>
					{#if mySkills.size}<span class="badge badge-hit">On your profile</span>{/if}
				</div>
				<DataState res={skills}>
					{#snippet children(d)}
						<Chart
							type="bar" horizontal height={Math.max(260, d.items.length * 26)}
							labels={d.items.map((i) => i.skill)}
							values={d.items.map((i) => i.count)}
							colors={d.items.map((i) => (mySkills.has(i.skill.toLowerCase()) ? 'var(--color-accent)' : 'var(--color-primary)'))}
							ariaLabel="Most requested skills: {d.items.map((i) => `${i.skill} ${i.count}`).join(', ')}"
						/>
					{/snippet}
				</DataState>
			</section>
		</div>

		<section class="card chart-card trend">
			<div class="card-head row wrap">
				<div><h2>Demand trend</h2><p class="hint">Job postings over time{trendSkill ? ` · ${trendSkill}` : cluster ? ` · ${cluster}` : ''}</p></div>
				{#if skills.data?.items.length}
					<div class="field" style="min-width:200px">
						<label for="trend-skill" class="sr-only">Skill</label>
						<select id="trend-skill" class="input" bind:value={trendSkill}>
							<option value="">{cluster ? 'All skills in cluster' : 'Select a skill'}</option>
							{#each skills.data.items as s (s.skill)}<option value={s.skill}>{s.skill}</option>{/each}
						</select>
					</div>
				{/if}
			</div>
			{#if !cluster && !trendSkill}
				<div class="empty"><ChartNoAxesColumnIncreasing size={28} aria-hidden="true" /><h3>Choose a cluster or skill</h3><p>Select a focus cluster or a skill to see how demand changes over time.</p></div>
			{:else}
				<DataState res={trend}>
					{#snippet children(d)}
						<Chart type="line" labels={d.series.map((p) => p.period)} values={d.series.map((p) => p.count)} ariaLabel="Postings over time" />
					{/snippet}
				</DataState>
			{/if}
		</section>
	{/if}
</main>

<style>
	.filters { display: flex; flex-wrap: wrap; align-items: flex-end; gap: var(--space-4); margin-bottom: var(--space-4); background: var(--color-brand-tint); }
	.windows { flex-wrap: wrap; }
	.updated { margin-left: auto; padding-bottom: 8px; }
	.summary { margin-bottom: var(--space-4); }
	.stat { display: flex; align-items: center; gap: var(--space-3); }
	.stat strong { display: block; margin-top: 2px; font-size: 1.125rem; overflow-wrap: anywhere; }
	.icon { flex: none; display: inline-grid; place-items: center; width: 40px; height: 40px; border-radius: 10px; background: var(--color-brand-tint); color: var(--color-primary); }
	.chart-card, .access { min-width: 0; box-shadow: var(--shadow-card); }
	.card-head { flex-wrap: wrap; }
	.cluster-card { display: flex; flex-direction: column; }
	.cluster-chart { display: grid; align-items: center; flex: 1; padding-block: var(--space-3); }
	.cluster-bars { display: grid; gap: var(--space-4); list-style: none; margin: 0; padding: 0; }
	.cluster-row { display: flex; align-items: baseline; justify-content: space-between; gap: var(--space-2); margin-bottom: 6px; }
	.cluster-name { font-weight: 500; overflow-wrap: anywhere; }
	.cluster-value { display: inline-flex; align-items: baseline; gap: var(--space-2); font-variant-numeric: tabular-nums; font-weight: 600; white-space: nowrap; }
	.cluster-track { height: 10px; overflow: hidden; border-radius: 999px; background: var(--color-muted); }
	.cluster-fill { height: 100%; border-radius: inherit; transition: width 0.2s ease; }
	.trend { margin-top: var(--space-4); }
	.access { display: grid; justify-items: center; gap: var(--space-3); padding: var(--space-6); }
	.access h2 { color: var(--color-foreground); }
	@media (max-width: 600px) { .updated { margin-left: 0; padding-bottom: 0; } }
</style>
