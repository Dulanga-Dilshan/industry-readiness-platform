<script lang="ts">
	import { api } from '$lib/api';
	import { auth } from '$lib/auth.svelte';
	import { needsLogin } from '$lib/errors';
	import { formatDate, isStale } from '$lib/format';
	import { resource } from '$lib/resource.svelte';
	import { CLUSTERS, type ClusterDemand, type TopSkills } from '$lib/types';
	import Logo from '$lib/components/Logo.svelte';
	import { Briefcase, Sparkles, MessagesSquare, ArrowRight, Lock, TriangleAlert, Database, RefreshCw } from '@lucide/svelte';

	const WINDOW = '30d';
	// real data only: each call re-runs when the visitor logs in or out
	const demand = resource((signal) => { void auth.user; return api<ClusterDemand>('/analytics/cluster-demand', { query: { window: WINDOW }, signal }); });
	const skills = resource((signal) => { void auth.user; return api<TopSkills>('/analytics/top-skills', { query: { window: WINDOW, limit: 8 }, signal }); });

	const color = (c: string) => `var(--c${Math.max(0, CLUSTERS.indexOf(c as (typeof CLUSTERS)[number])) + 1})`;
	const asOf = $derived(demand.data?.as_of ?? skills.data?.as_of);
	const maxCount = $derived(Math.max(1, ...(demand.data?.items.map((i) => i.count) ?? [1])));
	const locked = $derived(needsLogin(demand.error) || needsLogin(skills.error));
	const noData = $derived(demand.error?.code === 'no_data');

	const sections = [
		{ href: '/jobs', icon: Briefcase, title: 'Jobs', text: 'Browse real IT job postings, filter by cluster, skill and location, and see which skills each employer asks for.', cta: 'Explore jobs' },
		{ href: '/advisor', icon: Sparkles, title: 'AI Career Advisor', text: 'Ask about roles, skills and next steps. Answers draw on market data and are personalised to your profile.', cta: 'Open the advisor', note: 'Log in required' },
		{ href: '/community', icon: MessagesSquare, title: 'Community', text: 'Browse topics, ask questions and share knowledge about technologies and career paths with other students and developers.', cta: 'Join the discussion' }
	];
	const steps = [
		{ n: 1, title: 'See what employers want', text: 'Real postings are grouped into five career clusters and tagged with the skills they request.' },
		{ n: 2, title: 'Find roles that fit', text: 'Browse openings, check which required skills you already have and which you are missing.' },
		{ n: 3, title: 'Plan with the advisor', text: 'Talk through what to learn next, and compare your skills with a specific job.' }
	];
</script>

<svelte:head>
	<title>Industry Readiness: know what the IT job market wants</title>
	<meta name="description" content="Understand real IT job-market demand, explore openings, and plan the skills to build before you graduate." />
</svelte:head>

<main>
	<section class="hero container">
		<div class="copy">
			<span class="eyebrow">For university IT students</span>
			<h1>Know what the IT job market wants, before you graduate.</h1>
			<p class="lead">Industry Readiness turns real job postings into clear signals: which roles are open, which skills employers ask for, and what to build next.</p>
			<div class="row wrap" style="gap:12px">
				<a class="btn btn-primary cta" href="/jobs">Browse jobs <ArrowRight size={18} aria-hidden="true" /></a>
				<a class="btn cta" href="/advisor">Ask the Career Advisor</a>
			</div>
		</div>

		<aside class="snapshot card" aria-label="Market snapshot">
			<div class="snap-head">
				<div><h2>Market snapshot</h2><p class="hint">Job postings by cluster · last 30 days</p></div>
			</div>

			{#if locked}
				<div class="state"><Lock size={26} aria-hidden="true" /><h3>Log in to see live demand</h3><p>Market data is available to signed-in students.</p>
					<div class="row" style="justify-content:center"><a class="btn btn-outline btn-sm" href="/login">Log in</a><a class="btn btn-primary btn-sm" href="/register">Create account</a></div></div>
			{:else if noData}
				<div class="state"><Database size={26} aria-hidden="true" /><h3>Data is being collected</h3><p>The first scrape hasn't finished yet. Please check back soon.</p></div>
			{:else if demand.error && !demand.data}
				<div class="state"><TriangleAlert size={26} aria-hidden="true" /><h3>Couldn't load market data</h3><p>{demand.error.message}</p>
					<button class="btn btn-sm" onclick={() => { demand.reload(); skills.reload(); }}><RefreshCw size={14} aria-hidden="true" /> Retry</button></div>
			{:else if !demand.data}
				<div class="stack-sm" aria-busy="true">{#each [0, 1, 2, 3, 4] as i (i)}<div class="skeleton" style="height:34px"></div>{/each}</div>
			{:else}
				<ul class="bars">
					{#each demand.data.items as it (it.cluster)}
						<li>
							<div class="bar-label"><span>{it.cluster}</span><span class="muted">{it.count.toLocaleString()} · {it.share_pct.toFixed(0)}%</span></div>
							<div class="track"><div class="fill" style="width:{(it.count / maxCount) * 100}%;background:{color(it.cluster)}"></div></div>
						</li>
					{/each}
				</ul>
				{#if skills.data?.items.length}
					<div class="top-skills">
						<span class="label">Most requested skills</span>
						<div class="row wrap" style="gap:6px">{#each skills.data.items as s (s.skill)}<span class="badge">{s.skill}</span>{/each}</div>
					</div>
				{/if}
				<p class="hint asof">Data as of {formatDate(asOf)}</p>
				{#if isStale(asOf)}<div class="alert alert-warn small row" role="status"><TriangleAlert size={14} aria-hidden="true" /> This data is more than 48 hours old; a refresh may be in progress.</div>{/if}
			{/if}
		</aside>
	</section>

	<section class="container block">
		<h2 class="section-title">Explore the platform</h2>
		<div class="grid grid-3">
			{#each sections as s (s.href)}
				<a href={s.href} class="card feature">
					<span class="icon"><s.icon size={22} aria-hidden="true" /></span>
					<h3>{s.title}</h3>
					<p>{s.text}</p>
					<span class="go">{s.cta} <ArrowRight size={16} aria-hidden="true" />{#if s.note && !auth.user}<span class="badge" style="margin-left:8px">{s.note}</span>{/if}</span>
				</a>
			{/each}
		</div>
	</section>

	<section class="container block">
		<h2 class="section-title">How it works</h2>
		<ol class="steps">
			{#each steps as s (s.n)}
				<li><span class="num">{s.n}</span><div><h3>{s.title}</h3><p>{s.text}</p></div></li>
			{/each}
		</ol>
	</section>
</main>

<footer class="foot">
	<div class="container foot-inner">
		<Logo size={28} label />
		<nav aria-label="Footer" class="row" style="gap:20px"><a href="/jobs">Jobs</a><a href="/advisor">Advisor</a><a href="/community">Community</a></nav>
		<p class="hint">Job data is collected from public postings and can lag behind the original sites.</p>
	</div>
</footer>

<style>
	main { background: var(--color-background); }
	.hero { display: grid; grid-template-columns: minmax(0, 1.1fr) minmax(0, 0.9fr); gap: 56px; align-items: center; padding-top: 72px; padding-bottom: 72px; }
	.eyebrow { display: inline-block; padding: 4px 12px; border-radius: 999px; background: var(--color-brand-tint); color: var(--color-primary); font-size: 0.8125rem; font-weight: 600; }
	h1 { margin: 18px 0 16px; font-size: clamp(2.1rem, 4.2vw, 3.25rem); line-height: 1.1; font-weight: 700; letter-spacing: -0.02em; color: var(--color-navy); }
	.lead { font-size: 1.125rem; line-height: 1.6; color: var(--color-muted-foreground); max-width: 540px; margin-bottom: 28px; }
	.cta { min-height: 48px; padding: 0 22px; font-size: 1rem; }

	.snapshot { padding: var(--space-5); box-shadow: var(--shadow-card); }
	.snap-head { margin-bottom: var(--space-4); }
	.bars { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 14px; }
	.bar-label { display: flex; justify-content: space-between; font-size: 0.9375rem; margin-bottom: 5px; }
	.track { height: 10px; border-radius: 999px; background: var(--color-muted); overflow: hidden; }
	.fill { height: 100%; border-radius: 999px; transition: width 0.4s ease; }
	.top-skills { margin-top: var(--space-5); padding-top: var(--space-4); border-top: 1px solid var(--color-border); }
	.label { display: block; font-size: 0.8125rem; font-weight: 600; color: var(--color-muted-foreground); margin-bottom: 8px; }
	.asof { margin-top: var(--space-4); }
	.state { display: flex; flex-direction: column; align-items: center; gap: 8px; text-align: center; padding: var(--space-5) var(--space-3); color: var(--color-muted-foreground); }
	.state h3 { color: var(--color-foreground); }

	.block { padding-top: 24px; padding-bottom: 48px; }
	.section-title { font-size: 1.5rem; margin-bottom: var(--space-5); }
	.feature { display: flex; flex-direction: column; gap: 10px; padding: var(--space-5); text-decoration: none; color: inherit; box-shadow: var(--shadow-card); transition: border-color 0.15s ease, transform 0.15s ease; }
	.feature:hover { border-color: var(--color-primary); transform: translateY(-2px); }
	.feature h3 { font-size: 1.125rem; }
	.feature p { color: var(--color-muted-foreground); line-height: 1.55; flex: 1; }
	.icon { width: 44px; height: 44px; display: grid; place-items: center; border-radius: 12px; background: var(--color-brand-tint); color: var(--color-primary); }
	.go { display: inline-flex; align-items: center; gap: 6px; color: var(--color-primary); font-weight: 600; margin-top: 6px; }

	.steps { list-style: none; margin: 0; padding: 0; display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: var(--space-5); }
	.steps li { display: flex; gap: 14px; }
	.steps p { color: var(--color-muted-foreground); line-height: 1.55; margin-top: 4px; }
	.num { flex: none; width: 34px; height: 34px; border-radius: 50%; display: grid; place-items: center; background: var(--color-primary); color: var(--color-on-primary); font-weight: 700; }

	.foot { border-top: 1px solid var(--color-border); background: var(--color-card); }
	.foot-inner { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: var(--space-4); padding-top: var(--space-5); padding-bottom: var(--space-5); }
	.foot a { color: var(--color-muted-foreground); text-decoration: none; font-weight: 500; }
	.foot a:hover { color: var(--color-primary); }

	@media (max-width: 980px) { .hero { grid-template-columns: 1fr; padding-top: 40px; gap: 32px; } .steps { grid-template-columns: 1fr; } }
</style>
