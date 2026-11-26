<script lang="ts">
	import { api } from '$lib/api';
	import { resource } from '$lib/resource.svelte';
	import { profileStore } from '$lib/profile.svelte';
	import { formatDate, isStale } from '$lib/format';
	import { CLUSTERS, WINDOWS, type ClusterDemand, type ClusterName, type DemandTrend, type TopSkills, type Window } from '$lib/types';
	import Chart from '$lib/components/Chart.svelte';
	import DataState from '$lib/components/DataState.svelte';
	import { TriangleAlert } from '@lucide/svelte';

	const CLUSTER_COLOR = Object.fromEntries(CLUSTERS.map((c, i) => [c, `var(--c${i + 1})`]));

	let win = $state<Window>('6m');
	let cluster = $state<ClusterName | ''>(profileStore.data?.target_cluster ?? '');
	let trendSkill = $state('');

	const demand = resource((signal) => api<ClusterDemand>('/analytics/cluster-demand', { query: { window: win }, signal }));
	const skills = resource((signal) => api<TopSkills>('/analytics/top-skills', { query: { cluster, window: win, limit: 15 }, signal }));
	const trend = resource((signal) =>
		cluster || trendSkill
			? api<DemandTrend>('/analytics/demand-trend', { query: { cluster, skill: trendSkill, window: win }, signal })
			: undefined
	);

	const mySkills = $derived(new Set((profileStore.data?.self_assessed_skills ?? []).map((s) => s.toLowerCase())));
	const asOf = $derived(demand.data?.as_of ?? skills.data?.as_of);

	// a skill chosen for the trend only makes sense for the list it came from
	$effect(() => {
		void cluster;
		trendSkill = '';
	});
</script>

<svelte:head><title>Dashboard · Industry Readiness</title></svelte:head>

<div class="page">
	<div class="page-head">
		<div>
			<h1>Market dashboard</h1>
			<p>What employers are asking for right now{asOf ? ` · data as of ${formatDate(asOf)}` : ''}</p>
		</div>
		<div class="row wrap">
			<div class="field">
				<label for="cluster" class="sr-only">Focus cluster</label>
				<select id="cluster" class="input" bind:value={cluster}>
					<option value="">All clusters</option>
					{#each CLUSTERS as c (c)}<option value={c}>{c}</option>{/each}
				</select>
			</div>
			<div class="segmented" role="group" aria-label="Time window">
				{#each WINDOWS as w (w.value)}
					<button aria-pressed={win === w.value} onclick={() => (win = w.value)}>{w.label}</button>
				{/each}
			</div>
		</div>
	</div>

	{#if isStale(asOf)}
		<div class="alert alert-warn row" style="margin-bottom:var(--space-4)" role="status">
			<TriangleAlert size={16} aria-hidden="true" /> This data is more than 48 hours old; a refresh may be in progress.
		</div>
	{/if}

	<div class="grid grid-2">
		<section class="card">
			<div class="card-head"><h2>Demand by cluster</h2><span class="hint">job postings</span></div>
			<DataState res={demand}>
				{#snippet children(d)}
					<Chart
						type="bar" horizontal
						labels={d.items.map((i) => i.cluster)}
						values={d.items.map((i) => i.count)}
						colors={d.items.map((i) => CLUSTER_COLOR[i.cluster] ?? 'var(--color-primary)')}
						extra={(i) => `${d.items[i].share_pct.toFixed(1)}% of postings`}
						ariaLabel="Job postings per cluster: {d.items.map((i) => `${i.cluster} ${i.count}`).join(', ')}"
					/>
				{/snippet}
			</DataState>
		</section>

		<section class="card">
			<div class="card-head">
				<h2>Top skills{cluster ? ` · ${cluster}` : ''}</h2>
				<span class="hint"><span class="badge badge-hit">green</span> = on your profile</span>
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

	<section class="card" style="margin-top:var(--space-4)">
		<div class="card-head">
			<h2>Demand trend{trendSkill ? ` · ${trendSkill}` : cluster ? ` · ${cluster}` : ''}</h2>
			{#if skills.data?.items.length}
				<div class="field" style="min-width:200px">
					<label for="trend-skill" class="sr-only">Skill</label>
					<select id="trend-skill" class="input" bind:value={trendSkill}>
						<option value="">Whole cluster</option>
						{#each skills.data.items as s (s.skill)}<option value={s.skill}>{s.skill}</option>{/each}
					</select>
				</div>
			{/if}
		</div>
		{#if !cluster && !trendSkill}
			<div class="empty"><h3>Pick a cluster</h3><p>Choose a focus cluster above to see how its demand changes over time.</p></div>
		{:else}
			<DataState res={trend}>
				{#snippet children(d)}
					<Chart type="line" labels={d.series.map((p) => p.period)} values={d.series.map((p) => p.count)} ariaLabel="Postings over time" />
				{/snippet}
			</DataState>
		{/if}
	</section>
</div>
