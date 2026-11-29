<script lang="ts">
	import { untrack } from 'svelte';
	import { page } from '$app/state';
	import { api } from '$lib/api';
	import { auth } from '$lib/auth.svelte';
	import { needsLogin } from '$lib/errors';
	import { formatDate, relativeDays } from '$lib/format';
	import { profileStore } from '$lib/profile.svelte';
	import { resource } from '$lib/resource.svelte';
	import { CLUSTERS, type Job, type JobDetail, type JobList, type TopSkills } from '$lib/types';
	import CompareModal from '$lib/components/CompareModal.svelte';
	import CompanyLogo from '$lib/components/CompanyLogo.svelte';
	import { Search, ChevronLeft, ChevronRight, X, MapPin, Clock, ExternalLink, GitCompareArrows, Lock, MousePointerClick } from '@lucide/svelte';

	const LIMIT = 12; // 2 columns x 6 rows
	let qInput = $state('');
	let q = $state('');
	let cluster = $state('');
	let location = $state('');
	let days = $state('');
	let skillFilter = $state<string[]>([]);
	let skillDraft = $state('');
	let offset = $state(0);
	let selectedKey = $state<string | null>(null);
	let compareJob = $state<Job | null>(null);

	let timer: ReturnType<typeof setTimeout>;
	function onQuery() {
		clearTimeout(timer);
		timer = setTimeout(() => { q = qInput.trim(); offset = 0; }, 300);
	}
	const resetPage = () => (offset = 0);
	const requestedCluster = $derived(page.url.searchParams.get('cluster'));
	$effect(() => {
		cluster = CLUSTERS.find((name) => name === requestedCluster) ?? '';
		resetPage();
	});

	// Public browsing: works without a token if the backend allows it; otherwise a "log in" state is shown.
	const jobs = resource((signal) => {
		void auth.user;
		return api<JobList>('/jobs', { query: { q, cluster, skills: skillFilter.join(','), location, posted_within_days: days, limit: LIMIT, offset }, signal });
	});
	const suggestions = resource((signal) => { void auth.user; return api<TopSkills>('/analytics/top-skills', { query: { limit: 30 }, signal }); });
	const detail = resource((signal) => (selectedKey ? api<JobDetail>(`/jobs/${encodeURIComponent(selectedKey)}`, { signal }) : undefined));

	// keep a job selected so the detail panel is never empty while results exist
	$effect(() => {
		const items = jobs.data?.items;
		untrack(() => {
			if (items?.length && !items.some((j) => j.key === selectedKey)) selectedKey = items[0].key;
			if (items && !items.length) selectedKey = null;
		});
	});

	const fromList = $derived(jobs.data?.items.find((j) => j.key === selectedKey));
	const fullDetail = $derived(detail.data?.job.key === selectedKey ? detail.data.job : undefined);
	const job = $derived<Job | undefined>(fullDetail ?? fromList);
	const loadingDetail = $derived(!!selectedKey && !fullDetail && detail.loading);
	const comparableJob = $derived(fullDetail?.description?.trim() ? fullDetail : null);

	const mine = $derived(new Set((profileStore.data?.self_assessed_skills ?? []).map((s) => s.toLowerCase())));
	const matched = $derived(job?.skills?.filter((s) => mine.has(s.toLowerCase())).length ?? 0);
	const total = $derived(jobs.data?.total ?? 0);
	const hasFilters = $derived(!!(q || cluster || location || days || skillFilter.length));
	const locked = $derived(needsLogin(jobs.error));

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

<div class="explorer">
	<!-- ============ left: browse ============ -->
	<section class="left" aria-label="Job listings">
		<div class="filters">
			<div class="f-row">
				<div class="search">
					<Search size={16} aria-hidden="true" />
					<input class="input" placeholder="Search title or company" aria-label="Search jobs" bind:value={qInput} oninput={onQuery} />
				</div>
				<select class="input" aria-label="Cluster" bind:value={cluster} onchange={resetPage}>
					<option value="">All clusters</option>
					{#each CLUSTERS as c (c)}<option value={c}>{c}</option>{/each}
				</select>
				<input class="input" placeholder="Location" aria-label="Location" bind:value={location} onchange={resetPage} />
				<select class="input" aria-label="Posted" bind:value={days} onchange={resetPage}>
					<option value="">Any time</option>
					<option value="1">Last 24 hours</option>
					<option value="7">Last 7 days</option>
					<option value="30">Last 30 days</option>
					<option value="90">Last 90 days</option>
				</select>
				<input class="input" list="skill-list" placeholder="Add a skill" aria-label="Must include skill" bind:value={skillDraft}
					onkeydown={(e) => { if (e.key === 'Enter') { e.preventDefault(); addSkill(); } }} onchange={addSkill} />
				<datalist id="skill-list">{#each suggestions.data?.items ?? [] as s (s.skill)}<option value={s.skill}></option>{/each}</datalist>
			</div>
			<div class="f-meta">
				<span class="small muted" aria-live="polite">{jobs.data ? `${total.toLocaleString()} job${total === 1 ? '' : 's'}` : ' '}</span>
				{#each skillFilter as s (s)}
					<span class="badge">{s}
						<button class="x" aria-label="Remove skill filter {s}" onclick={() => { skillFilter = skillFilter.filter((x) => x !== s); resetPage(); }}><X size={12} aria-hidden="true" /></button>
					</span>
				{/each}
				{#if hasFilters}<button class="btn btn-ghost btn-sm" onclick={clearAll}>Clear filters</button>{/if}
			</div>
		</div>

		<div class="results">
			{#if locked}
				<div class="empty card">
					<Lock size={28} aria-hidden="true" />
					<h3>Log in to browse jobs</h3>
					<p>Job listings are currently available to signed-in students.</p>
					<div class="row" style="justify-content:center;margin-top:12px"><a class="btn btn-outline" href="/login?next=/jobs">Log in</a><a class="btn btn-primary" href="/register">Create account</a></div>
				</div>
			{:else if jobs.error && !jobs.data}
				<div class="alert alert-error row" role="alert"><span>{jobs.error.message}</span><span class="spacer"></span><button class="btn btn-sm" onclick={() => jobs.reload()}>Retry</button></div>
			{:else if !jobs.data}
				<div class="grid-jobs" aria-busy="true">{#each [0, 1, 2, 3, 4, 5] as i (i)}<div class="skeleton" style="height:190px;border-radius:14px"></div>{/each}</div>
			{:else if jobs.data.items.length === 0}
				<div class="empty card"><h3>No jobs match</h3><p>Try removing a filter or widening the date range.</p></div>
			{:else}
				<div class="grid-jobs" style:opacity={jobs.loading ? 0.6 : 1}>
					{#each jobs.data.items as j (j.key)}
						{@const on = j.key === selectedKey}
						<button class="job-card" class:on aria-pressed={on} onclick={() => (selectedKey = j.key)}>
							<span class="top">
								<CompanyLogo src={j.company_logo_url} />
								<span class="titles">
									<span class="title">{j.title}</span>
									<span class="company">{j.company}</span>
								</span>
							</span>
							{#if j.cluster}<span class="badge cluster">{j.cluster}</span>{/if}
							<span class="skills">
								{#each (j.skills ?? []).slice(0, 6) as s (s)}<span class="badge" class:badge-hit={mine.has(s.toLowerCase())}>{s}</span>{/each}
								{#if (j.skills?.length ?? 0) > 6}<span class="more">+{(j.skills?.length ?? 0) - 6}</span>{/if}
							</span>
							<span class="meta">
								{#if j.location}<span><MapPin size={14} aria-hidden="true" /> {j.location}</span>{/if}
								<span><Clock size={14} aria-hidden="true" /> {relativeDays(j.posted_at ?? j.collected_at)}</span>
							</span>
						</button>
					{/each}
				</div>
				<div class="pager">
					<span class="small muted">{offset + 1}–{Math.min(offset + LIMIT, total)} of {total.toLocaleString()}</span>
					<span class="spacer"></span>
					<button class="btn btn-sm" disabled={offset === 0} onclick={() => (offset = Math.max(0, offset - LIMIT))}><ChevronLeft size={16} aria-hidden="true" /> Previous</button>
					<button class="btn btn-sm" disabled={offset + LIMIT >= total} onclick={() => (offset += LIMIT)}>Next <ChevronRight size={16} aria-hidden="true" /></button>
				</div>
			{/if}
		</div>
	</section>

	<!-- ============ right: selected job ============ -->
	<aside class="detail" aria-label="Selected job">
		{#if job}
			<header class="d-head">
				<CompanyLogo src={job.company_logo_url} large />
				<div class="d-titles">
					<h2>{job.title}</h2>
					<p class="company">{job.company}</p>
					<div class="d-meta">
						{#if job.cluster}<span class="badge">{job.cluster}</span>{/if}
						{#if job.location}<span><MapPin size={14} aria-hidden="true" /> {job.location}</span>{/if}
						{#if job.posted_at ?? job.collected_at}<span><Clock size={14} aria-hidden="true" /> {relativeDays(job.posted_at ?? job.collected_at)}{job.posted_at ? ` · ${formatDate(job.posted_at)}` : ''}</span>{/if}
					</div>
				</div>
			</header>

			<div class="d-body">
				{#if job.skills?.length}
					<section>
						<div class="sec-head">
							<h3>Skills requested</h3>
							{#if auth.user && mine.size}<span class="small muted">You have {matched} of {job.skills.length}</span>{/if}
						</div>
						<div class="row wrap" style="gap:8px">
							{#each job.skills as s (s)}<span class="badge sk" class:badge-hit={mine.has(s.toLowerCase())}>{s}</span>{/each}
						</div>
					</section>
				{/if}
				<section>
					<h3>Description</h3>
					{#if loadingDetail}
						<div class="stack-sm" aria-busy="true">{#each [100, 92, 96, 70] as w (w)}<div class="skeleton" style="height:14px;width:{w}%"></div>{/each}</div>
					{:else if job.description?.trim()}
						<!-- untrusted scraped text: always plain text, never HTML -->
						<div class="desc">{job.description}</div>
					{:else}
						<p class="muted">Description not provided. Comparison requires a job description.</p>
					{/if}
				</section>
			</div>

			<footer class="d-foot">
				<a class="btn btn-primary apply" href={job.link} target="_blank" rel="noopener noreferrer">Apply <ExternalLink size={16} aria-hidden="true" /></a>
				<button class="btn btn-icon tip" data-tip={comparableJob ? 'Compare my skill' : loadingDetail ? 'Loading job description' : 'Comparison requires a job description'}
					aria-label="Compare my skill" disabled={!comparableJob} onclick={() => (compareJob = comparableJob)}>
					<GitCompareArrows size={18} aria-hidden="true" />
				</button>
			</footer>
		{:else}
			<div class="d-empty"><MousePointerClick size={28} aria-hidden="true" /><h3>Select a job</h3><p>Its details will appear here.</p></div>
		{/if}
	</aside>
</div>

<CompareModal bind:job={compareJob} />

<style>
	.explorer { display: grid; grid-template-columns: 65fr 35fr; height: calc(100dvh - var(--nav-h)); max-width: 1680px; margin: 0 auto; }
	/* left */
	.left { display: flex; flex-direction: column; min-width: 0; min-height: 0; }
	.filters { flex: none; padding: var(--space-5) var(--space-5) var(--space-3); }
	.f-row { display: grid; grid-template-columns: minmax(180px, 2fr) repeat(4, minmax(110px, 1fr)); gap: var(--space-2); }
	.search { position: relative; }
	.search :global(svg) { position: absolute; left: 12px; top: 12px; color: var(--color-muted-foreground); }
	.search .input { padding-left: 36px; }
	.f-meta { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-top: 10px; min-height: 28px; }
	.x { display: inline-flex; width: 18px; height: 18px; align-items: center; justify-content: center; border: 0; border-radius: 50%; background: transparent; color: inherit; cursor: pointer; }
	.results { flex: 1; min-height: 0; overflow-y: auto; padding: var(--space-2) var(--space-5) var(--space-5); }
	.grid-jobs { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--space-4); transition: opacity 0.15s ease; }
	.pager { display: flex; align-items: center; gap: var(--space-2); margin-top: var(--space-5); }
	.empty.card { margin-top: var(--space-4); }

	.job-card { display: flex; flex-direction: column; gap: 14px; padding: 20px; text-align: left; font: inherit; color: inherit; background: var(--color-card); border: 1px solid var(--color-border); border-radius: 14px; cursor: pointer; box-shadow: var(--shadow-card); transition: border-color 0.15s ease, box-shadow 0.15s ease; }
	.job-card:hover { border-color: var(--color-brand-soft); }
	.job-card.on { border-color: var(--color-primary); box-shadow: 0 0 0 1px var(--color-primary); }
	.top { display: flex; gap: 12px; align-items: flex-start; }
	.titles { display: flex; flex-direction: column; min-width: 0; }
	.title { font-weight: 600; font-size: 1.0625rem; line-height: 1.3; display: -webkit-box; -webkit-line-clamp: 2; line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
	.company { color: var(--color-muted-foreground); font-size: 0.9375rem; }
	.cluster { align-self: flex-start; background: var(--color-brand-tint); color: var(--color-primary); }
	.skills { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }
	.more { font-size: 0.8125rem; color: var(--color-muted-foreground); font-weight: 500; }
	.meta { display: flex; flex-wrap: wrap; gap: 14px; margin-top: auto; font-size: 0.875rem; color: var(--color-muted-foreground); }
	.meta span { display: inline-flex; align-items: center; gap: 5px; }

	/* right */
	.detail { display: flex; flex-direction: column; min-height: 0; background: var(--color-card); border-left: 1px solid var(--color-border); }
	.d-head { flex: none; display: flex; gap: 16px; padding: var(--space-5) var(--space-5) var(--space-4); border-bottom: 1px solid var(--color-border); }
	.d-titles { min-width: 0; }
	.d-titles h2 { font-size: 1.375rem; line-height: 1.25; letter-spacing: -0.01em; overflow-wrap: anywhere; }
	.d-meta { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 14px; margin-top: 10px; font-size: 0.875rem; color: var(--color-muted-foreground); }
	.d-meta > span { display: inline-flex; align-items: center; gap: 5px; }
	.d-body { flex: 1; min-height: 0; overflow-y: auto; padding: var(--space-5); display: flex; flex-direction: column; gap: var(--space-5); }
	.d-body h3 { font-size: 0.8125rem; text-transform: uppercase; letter-spacing: 0.06em; color: var(--color-muted-foreground); margin-bottom: 10px; }
	.sec-head { display: flex; align-items: baseline; justify-content: space-between; }
	.sec-head h3 { margin-bottom: 10px; }
	.sk { font-size: 0.8125rem; padding: 3px 10px; }
	.desc { white-space: pre-wrap; overflow-wrap: anywhere; max-width: 68ch; line-height: 1.7; font-size: 0.9688rem; }
	.d-foot { flex: none; display: flex; gap: var(--space-2); padding: var(--space-4) var(--space-5); border-top: 1px solid var(--color-border); background: var(--color-card); }
	.apply { flex: 1; min-height: 46px; }
	.d-foot .btn-icon { width: 46px; min-height: 46px; }
	.d-empty { margin: auto; text-align: center; color: var(--color-muted-foreground); display: flex; flex-direction: column; align-items: center; gap: 6px; padding: var(--space-5); }
	.d-empty h3 { color: var(--color-foreground); }

	.tip { position: relative; }
	.tip::after { content: attr(data-tip); position: absolute; bottom: calc(100% + 10px); right: 0; padding: 6px 10px; border-radius: 8px; background: var(--color-foreground); color: var(--color-background); font-size: 0.8125rem; font-weight: 500; white-space: nowrap; opacity: 0; pointer-events: none; transition: opacity 0.12s ease; }
	.tip:hover::after, .tip:focus-visible::after { opacity: 1; }

	@media (max-width: 1100px) { .explorer { grid-template-columns: 1fr; height: auto; } .results { overflow: visible; } .detail { border-left: 0; border-top: 1px solid var(--color-border); } .f-row { grid-template-columns: 1fr 1fr; } }
</style>
