<script lang="ts">
	import { api } from '$lib/api';
	import { resource } from '$lib/resource.svelte';
	import { profileStore } from '$lib/profile.svelte';
	import { relativeDays } from '$lib/format';
	import { CLUSTERS, type JobList, type TopSkills } from '$lib/types';
	import DataState from '$lib/components/DataState.svelte';
	import JobDrawer from '$lib/components/JobDrawer.svelte';
	import { Search, ChevronLeft, ChevronRight, X } from '@lucide/svelte';

	const LIMIT = 15;
	let qInput = $state('');
	let q = $state('');
	let cluster = $state('');
	let location = $state('');
	let days = $state('');
	let skillFilter = $state<string[]>([]);
	let skillDraft = $state('');
	let offset = $state(0);
	let openKey = $state<string | null>(null);

	// debounce text search, and always return to page 1 when a filter changes
	let timer: ReturnType<typeof setTimeout>;
	function onQuery() {
		clearTimeout(timer);
		timer = setTimeout(() => { q = qInput.trim(); offset = 0; }, 300);
	}
	const resetPage = () => (offset = 0);

	const jobs = resource((signal) =>
		api<JobList>('/jobs', {
			query: { q, cluster, skills: skillFilter.join(','), location, posted_within_days: days, limit: LIMIT, offset },
			signal
		})
	);
	const suggestions = resource((signal) => api<TopSkills>('/analytics/top-skills', { query: { limit: 30 }, signal }));

	const mine = $derived(new Set((profileStore.data?.self_assessed_skills ?? []).map((s) => s.toLowerCase())));
	const total = $derived(jobs.data?.total ?? 0);
	const hasFilters = $derived(!!(q || cluster || location || days || skillFilter.length));

	function addSkill() {
		const v = skillDraft.trim();
		if (v && !skillFilter.some((s) => s.toLowerCase() === v.toLowerCase())) { skillFilter = [...skillFilter, v]; resetPage(); }
		skillDraft = '';
	}
	function clearAll() {
		qInput = q = cluster = location = days = '';
		skillFilter = [];
		offset = 0;
	}
</script>

<svelte:head><title>Jobs · Industry Readiness</title></svelte:head>

<div class="page">
	<div class="page-head">
		<div><h1>Job board</h1><p>Browse live postings and spot the skills you're missing</p></div>
	</div>

	<section class="card" style="margin-bottom:var(--space-4)">
		<div class="filters">
			<div class="field" style="grid-column: span 2">
				<label for="q">Search</label>
				<div style="position:relative">
					<Search size={16} aria-hidden="true" style="position:absolute;left:12px;top:12px;color:var(--color-muted-foreground)" />
					<input id="q" class="input" style="padding-left:36px" placeholder="Title or company" bind:value={qInput} oninput={onQuery} />
				</div>
			</div>
			<div class="field">
				<label for="jc">Cluster</label>
				<select id="jc" class="input" bind:value={cluster} onchange={resetPage}>
					<option value="">All</option>
					{#each CLUSTERS as c (c)}<option value={c}>{c}</option>{/each}
				</select>
			</div>
			<div class="field">
				<label for="jl">Location</label>
				<input id="jl" class="input" placeholder="e.g. Colombo" bind:value={location} onchange={resetPage} />
			</div>
			<div class="field">
				<label for="jd">Posted</label>
				<select id="jd" class="input" bind:value={days} onchange={resetPage}>
					<option value="">Any time</option>
					<option value="1">Last 24 hours</option>
					<option value="7">Last 7 days</option>
					<option value="30">Last 30 days</option>
					<option value="90">Last 90 days</option>
				</select>
			</div>
			<div class="field">
				<label for="js">Must include skill</label>
				<input id="js" class="input" list="skill-list" placeholder="Add, then Enter" bind:value={skillDraft}
					onkeydown={(e) => { if (e.key === 'Enter') { e.preventDefault(); addSkill(); } }} />
				<datalist id="skill-list">{#each suggestions.data?.items ?? [] as s (s.skill)}<option value={s.skill}></option>{/each}</datalist>
			</div>
		</div>
		{#if skillFilter.length || hasFilters}
			<div class="row wrap" style="margin-top:var(--space-3);gap:6px">
				{#each skillFilter as s (s)}
					<span class="badge">{s}
						<button class="btn btn-ghost" style="min-height:20px;width:20px;padding:0" aria-label="Remove skill filter {s}"
							onclick={() => { skillFilter = skillFilter.filter((x) => x !== s); resetPage(); }}><X size={12} aria-hidden="true" /></button>
					</span>
				{/each}
				<button class="btn btn-ghost btn-sm" onclick={clearAll}>Clear all filters</button>
			</div>
		{/if}
	</section>

	<section class="card" style="padding:0">
		<DataState res={jobs} height={320}>
			{#snippet children(d)}
				{#if d.items.length === 0}
					<div class="empty"><h3>No jobs match</h3><p>Try removing a filter or widening the date range.</p></div>
				{:else}
					<div class="table-wrap">
						<table>
							<thead><tr><th>Role</th><th>Cluster</th><th>Skills</th><th>Location</th><th>Posted</th></tr></thead>
							<tbody>
								{#each d.items as j (j.key)}
									<tr>
										<td>
											<button class="link-btn" onclick={() => (openKey = j.key)}>{j.title}</button>
											<div class="small muted">{j.company}</div>
										</td>
										<td>{#if j.cluster}<span class="badge">{j.cluster}</span>{/if}</td>
										<td>
											<div class="row wrap" style="gap:4px">
												{#each (j.skills ?? []).slice(0, 6) as s (s)}
													<span class="badge" class:badge-hit={mine.has(s.toLowerCase())}>{s}</span>
												{/each}
												{#if (j.skills?.length ?? 0) > 6}<span class="hint">+{(j.skills?.length ?? 0) - 6}</span>{/if}
											</div>
										</td>
										<td class="small">{j.location ?? '—'}</td>
										<td class="small" style="white-space:nowrap">{relativeDays(j.posted_at ?? j.collected_at)}</td>
									</tr>
								{/each}
							</tbody>
						</table>
					</div>
					<div class="row" style="padding:var(--space-3) var(--space-4);border-top:1px solid var(--color-border)">
						<span class="small muted">{offset + 1}–{Math.min(offset + LIMIT, total)} of {total}</span>
						<span class="spacer"></span>
						<button class="btn btn-sm" disabled={offset === 0} onclick={() => (offset = Math.max(0, offset - LIMIT))}><ChevronLeft size={16} aria-hidden="true" /> Previous</button>
						<button class="btn btn-sm" disabled={offset + LIMIT >= total} onclick={() => (offset += LIMIT)}>Next <ChevronRight size={16} aria-hidden="true" /></button>
					</div>
				{/if}
			{/snippet}
		</DataState>
	</section>
</div>

<JobDrawer bind:jobKey={openKey} mine={mine} />

<style>
	.filters { display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); gap: var(--space-3); }
	@media (max-width: 1000px) { .filters { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
</style>
