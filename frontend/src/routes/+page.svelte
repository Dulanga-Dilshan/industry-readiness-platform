<script lang="ts">
	import { api } from '$lib/api';
	import { auth } from '$lib/auth.svelte';
	import { needsLogin } from '$lib/errors';
	import { formatDate, isStale } from '$lib/format';
	import { resource } from '$lib/resource.svelte';
	import { CLUSTERS, type ClusterDemand, type ClusterName, type TopSkills } from '$lib/types';
	import Logo from '$lib/components/Logo.svelte';
	import { ArrowRight, ArrowUpRight, Briefcase, Cloud, CodeXml, Compass, Database, Lock, MessagesSquare, Network, RefreshCw, ShieldCheck, Sparkles, TriangleAlert } from '@lucide/svelte';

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
		{ href: '/jobs', icon: Briefcase, tone: 'blue', title: 'Jobs', text: 'Browse and filter real IT roles by career cluster and skills.', cta: 'Browse roles' },
		{ href: '/advisor', icon: Sparkles, tone: 'green', title: 'AI Career Advisor', text: 'Get personalised career and skill guidance.', cta: 'Meet the advisor', note: 'Log in required' },
		{ href: '/community', icon: MessagesSquare, tone: 'neutral', title: 'Community', text: 'Ask questions, share knowledge, and explore career paths with other students and developers.', cta: 'Join the discussion' }
	];
	const directions = {
		'Software Engineering': { label: 'Software', icon: CodeXml, tone: 'blue', text: 'Build digital products and systems', examples: ['Programming', 'Version control'] },
		'DevOps/Cloud': { label: 'Cloud', icon: Cloud, tone: 'green', text: 'Support reliable infrastructure', examples: ['Automation', 'Containers'] },
		'Cybersecurity': { label: 'Security', icon: ShieldCheck, tone: 'purple', text: 'Help protect systems and information', examples: ['Security monitoring', 'Access control'] },
		'Networking & Infrastructure': { label: 'Networking', icon: Network, tone: 'amber', text: 'Connect systems and keep networks running', examples: ['Routing', 'Troubleshooting'] },
		'Data & AI': { label: 'Data & AI', icon: Database, tone: 'teal', text: 'Use data to answer questions and build models', examples: ['Data analysis', 'Machine learning'] }
	} satisfies Record<ClusterName, { label: string; icon: typeof Cloud; tone: string; text: string; examples: string[] }>;
	const previewClusters = CLUSTERS.filter((cluster) => cluster !== 'Networking & Infrastructure');
	let direction = $state<ClusterName>('Software Engineering');
	const previewPaths = $derived([direction, ...previewClusters.filter((cluster) => cluster !== direction)].slice(0, 3));
	const jobsFor = (cluster: ClusterName) => `/jobs?${new URLSearchParams({ cluster })}`;
</script>

<svelte:head>
	<title>Industry Readiness · Understand the IT job market</title>
	<meta name="description" content="Understand real IT job-market demand, explore openings, and plan the skills to build before you graduate." />
</svelte:head>

<main>
	<section class="hero container landing-container">
		<div class="copy">
			<span class="eyebrow hero-eyebrow">For your next step in IT</span>
			<h1>Understand the IT job market before you graduate.</h1>
			<p class="lead">Explore real job openings, see which skills employers ask for, and get guidance on what to learn next.</p>
			<div class="row wrap hero-actions">
				<a class="btn btn-primary cta" href="/jobs">Explore jobs <ArrowUpRight size={16} aria-hidden="true" /></a>
				<a class="btn cta" href="/advisor">Meet your AI advisor <ArrowRight size={16} aria-hidden="true" /></a>
			</div>
			<p class="hero-note"><Compass size={15} aria-hidden="true" /> A clearer view of where your skills can take you.</p>
		</div>

		<aside class="explorer" aria-labelledby="explorer-title">
			<div class="explorer-head">
				<Logo size={23} /> <strong>Market explorer</strong> <span class="hint">/ Preview</span>
			</div>
			<div class="explorer-body">
				<p class="eyebrow subtle">Explore by direction</p>
				<h2 id="explorer-title">Find your path in IT</h2>
				<div class="direction-options" role="group" aria-label="Preview career directions">
					{#each previewClusters as cluster (cluster)}
						<button type="button" aria-pressed={direction === cluster} onclick={() => (direction = cluster)}>{directions[cluster].label}</button>
					{/each}
				</div>
				<div class="paths">
					<p class="eyebrow subtle">Career paths to explore</p>
					{#each previewPaths as cluster (cluster)}
						{@const path = directions[cluster]}
						<a class="path" href={jobsFor(cluster)}>
							<span class="icon" data-tone={path.tone}><path.icon size={17} aria-hidden="true" /></span>
							<span class="path-copy"><strong>{cluster}</strong><span>{path.text}</span></span>
							<ArrowUpRight size={15} aria-hidden="true" />
						</a>
					{/each}
				</div>
				<div class="examples row wrap" aria-live="polite">
					<span class="hint">Example skill areas</span>
					<div class="row wrap">{#each directions[direction].examples as skill (skill)}<span class="badge badge-hit">{skill}</span>{/each}</div>
				</div>
			</div>
		</aside>
	</section>

	<section class="features container landing-container" aria-labelledby="features-title">
		<p class="eyebrow">Start exploring</p>
		<h2 id="features-title" class="section-title">One place to make your next move clearer.</h2>
		<div class="grid grid-3">
			{#each sections as s (s.href)}
				<a href={s.href} class="card feature">
					<span class="icon" data-tone={s.tone}><s.icon size={21} aria-hidden="true" /></span>
					<h3>{s.title}{#if s.note && !auth.user}<span class="badge">{s.note}</span>{/if}</h3>
					<p>{s.text}</p>
					<span class="go">{s.cta} <ArrowRight size={15} aria-hidden="true" /></span>
				</a>
			{/each}
		</div>
	</section>

	<section class="career-section" id="career-clusters" aria-labelledby="clusters-title">
		<div class="container landing-container">
			<header class="career-head">
				<div><p class="eyebrow subtle">Career directions</p><h2 id="clusters-title" class="section-title">Explore five IT career clusters</h2></div>
				<p>See the kinds of skills employers request as you plan your next steps.</p>
			</header>
			<div class="cluster-grid">
				{#each CLUSTERS as cluster (cluster)}
					{@const path = directions[cluster]}
					<a class="card cluster-tile" href={jobsFor(cluster)}>
						<span class="icon" data-tone={path.tone}><path.icon size={18} aria-hidden="true" /></span>
						<span class="tile-label">{cluster} <ArrowUpRight size={15} aria-hidden="true" /></span>
					</a>
				{/each}
			</div>
			<p class="hint cluster-hint">Choose a cluster to browse jobs in that direction.</p>
		</div>
	</section>

	<section class="market container landing-container" aria-labelledby="market-title">
		<div>
			<p class="eyebrow">Live market data</p>
			<h2 id="market-title" class="section-title">See what employers are hiring for.</h2>
			<p>Compare job postings across career clusters and see the skills employers request most often.</p>
			<a class="btn cta market-cta" href="/market-performance">View market performance <ArrowRight size={16} aria-hidden="true" /></a>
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
				<a class="chart-link" href="/market-performance" aria-label="Explore the market performance behind this chart">
					<ul class="bars">
						{#each demand.data.items as it (it.cluster)}
							<li>
								<div class="bar-label"><span>{it.cluster}</span><span class="muted">{it.count.toLocaleString()} · {it.share_pct.toFixed(0)}%</span></div>
								<div class="track"><div class="fill" style="width:{(it.count / maxCount) * 100}%;background:{color(it.cluster)}"></div></div>
							</li>
						{/each}
					</ul>
				</a>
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

	<section class="closing container landing-container">
		<div>
			<p class="eyebrow subtle">Look ahead with clarity</p>
			<h2 class="section-title">Your career starts taking shape before graduation.</h2>
			<p>Explore IT directions and make more informed choices about what to learn next.</p>
		</div>
		<a class="btn btn-primary cta" href="#career-clusters">Explore career clusters <ArrowRight size={16} aria-hidden="true" /></a>
	</section>
</main>

<footer class="foot">
	<div class="container landing-container foot-inner">
		<div><strong>Industry Readiness</strong><p class="hint">Explore your future in IT.</p></div>
		<nav aria-label="Footer" class="row wrap"><a href="/jobs">Jobs</a><a href="/advisor">AI Advisor</a><a href="/community">Community</a></nav>
	</div>
</footer>

<style>
	main {
		--landing-bg: #f5f7fa;
		--landing-band: #edf2f7;
		--landing-ink: #172237;
		--landing-muted: #526378;
		--landing-border: #dce4ef;
		--landing-blue: #2453bd;
		--landing-on-blue: #fff;
		background: var(--landing-bg);
		color: var(--landing-ink);
	}
	.landing-container { max-width: 1180px; }
	.hero { display: grid; grid-template-columns: 1fr 1fr; gap: clamp(44px, 7vw, 96px); align-items: center; padding-block: 98px 104px; }
	.copy, .explorer { min-width: 0; }
	.eyebrow { color: var(--landing-blue); font-size: 0.6875rem; letter-spacing: 0.14em; text-transform: uppercase; font-weight: 700; }
	.eyebrow.subtle { color: var(--landing-muted); }
	.hero-eyebrow { display: inline-flex; align-items: center; gap: 8px; }
	.hero-eyebrow::before { content: ''; width: 7px; height: 7px; border-radius: 50%; background: currentColor; }
	h1 { margin: 22px 0; font-size: clamp(2.6rem, 4.45vw, 3.8rem); line-height: 1.08; font-weight: 700; letter-spacing: -0.048em; }
	.lead { font-size: 1.125rem; line-height: 1.65; color: var(--landing-muted); margin-bottom: 32px; }
	.cta { min-height: 50px; padding-inline: 20px; font-size: 0.875rem; font-weight: 600; border-radius: 10px; border-color: var(--landing-border); }
	.cta.btn-primary { background: var(--landing-blue); border-color: var(--landing-blue); color: var(--landing-on-blue); box-shadow: 0 4px 10px rgb(36 83 189 / 0.13); }
	.cta.btn-primary:hover { background: color-mix(in srgb, var(--landing-blue), var(--landing-ink) 15%); border-color: transparent; }
	.hero-note { display: flex; align-items: center; gap: 8px; margin-top: 20px; color: var(--landing-muted); font-size: 0.8125rem; }

	.explorer { position: relative; isolation: isolate; border: 1px solid var(--landing-border); border-radius: 20px; background: var(--color-card); box-shadow: 0 20px 48px rgb(38 57 89 / 0.11); }
	.explorer::before { position: absolute; z-index: -2; inset: 18px -18px -22px 24px; content: ''; border-radius: inherit; border: 1px solid var(--landing-border); background: var(--landing-band); }
	.explorer::after { position: absolute; z-index: -1; inset: 0; content: ''; border-radius: inherit; background: var(--color-card); }
	.explorer-head { display: flex; align-items: center; gap: 9px; min-height: 54px; padding-inline: 22px; border-bottom: 1px solid var(--landing-border); font-size: 0.8125rem; }
	.explorer-body { padding: var(--space-5); }
	.explorer-body h2 { margin-block: 6px 16px; font-size: 1.25rem; font-weight: 500; letter-spacing: -0.025em; }
	.direction-options { display: flex; flex-wrap: wrap; gap: var(--space-2); }
	.direction-options button { padding: 6px 10px; border: 1px solid var(--landing-border); border-radius: 8px; color: var(--landing-muted); background: var(--landing-bg); font: inherit; font-size: 0.75rem; font-weight: 600; cursor: pointer; }
	.direction-options button:hover, .direction-options button[aria-pressed='true'] { color: var(--landing-blue); background: var(--color-brand-tint); border-color: var(--color-brand-soft); }
	.paths { display: grid; gap: 8px; margin-top: 22px; padding-top: 20px; border-top: 1px solid var(--landing-border); }
	.path { display: flex; align-items: center; gap: 12px; min-height: 65px; padding: 10px 12px; border: 1px solid var(--landing-border); border-radius: 12px; text-decoration: none; color: inherit; }
	.path-copy { display: grid; gap: 3px; flex: 1; }
	.path-copy strong { font-size: 0.8125rem; }
	.path-copy span { color: var(--landing-muted); font-size: 0.75rem; }
	.path > :global(svg), .tile-label > :global(svg) { flex: none; color: var(--landing-muted); }
	.examples { justify-content: space-between; margin-top: 20px; }
	.examples .row { gap: 5px; }
	.examples .badge { border-radius: 6px; padding: 4px 8px; font-size: 0.6875rem; }

	.features { position: relative; padding-block: 76px 82px; }
	.features::before { position: absolute; inset: 0 24px auto; border-top: 1px solid var(--landing-border); content: ''; }
	.section-title { margin: 8px 0 24px; font-size: clamp(1.55rem, 3vw, 2rem); line-height: 1.15; letter-spacing: -0.035em; font-weight: 700; }
	.feature { display: flex; flex-direction: column; align-items: flex-start; gap: 10px; padding: 26px; min-height: 254px; }
	.feature, .cluster-tile { border-color: var(--landing-border); border-radius: 16px; text-decoration: none; color: inherit; }
	.feature:hover, .cluster-tile:hover, .path:hover { border-color: var(--landing-blue); }
	.feature h3 { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; margin-top: 12px; text-transform: uppercase; font-size: 0.875rem; }
	.feature h3 .badge { text-transform: none; border-radius: 5px; }
	.feature p, .career-head > p, .market > div > p:not(.eyebrow), .closing p:not(.eyebrow) { color: var(--landing-muted); font-size: 0.9375rem; line-height: 1.6; }
	.icon { flex: none; display: grid; place-items: center; width: 42px; height: 42px; border-radius: 11px; background: var(--color-muted); color: var(--landing-muted); }
	.path .icon, .cluster-tile .icon { width: 35px; height: 35px; border-radius: 9px; }
	.icon[data-tone='blue'] { background: var(--color-brand-tint); color: var(--landing-blue); }
	.icon[data-tone='green'] { background: color-mix(in srgb, #178364 10%, var(--color-card)); color: #146e55; }
	.icon[data-tone='purple'] { background: color-mix(in srgb, #7753b0 10%, var(--color-card)); color: #7051a6; }
	.icon[data-tone='amber'] { background: color-mix(in srgb, #97672c 10%, var(--color-card)); color: #865b25; }
	.icon[data-tone='teal'] { background: color-mix(in srgb, #317f94 10%, var(--color-card)); color: #2d7184; }
	.go { display: inline-flex; align-items: center; gap: 7px; margin-top: auto; padding-top: 18px; color: var(--landing-blue); font-weight: 600; font-size: 0.8125rem; }

	.career-section { padding-block: 76px 82px; scroll-margin-top: calc(var(--nav-h) + 16px); background: var(--landing-band); border-block: 1px solid var(--landing-border); }
	.career-head { display: flex; justify-content: space-between; align-items: end; gap: var(--space-5); margin-bottom: 26px; }
	.career-head .section-title { margin-bottom: 0; }
	.career-head > p { max-width: 345px; }
	.cluster-grid { display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: var(--space-3); }
	.cluster-tile { display: flex; flex-direction: column; justify-content: space-between; min-height: 148px; padding: 18px; }
	.tile-label { display: flex; align-items: end; justify-content: space-between; gap: 8px; font-weight: 600; font-size: 0.875rem; line-height: 1.3; overflow-wrap: anywhere; }
	.cluster-hint { margin-top: 18px; }

	.market { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: clamp(24px, 6vw, 80px); align-items: center; padding-block: 64px; }
	.market .section-title { margin-bottom: 12px; }
	.snapshot { padding: var(--space-5); border-color: var(--landing-border); border-radius: 16px; box-shadow: var(--shadow-card); }
	.snap-head { margin-bottom: var(--space-4); }
	.chart-link { display: block; padding: 8px; margin: -8px; border-radius: 8px; color: inherit; text-decoration: none; }
	.chart-link:hover, .chart-link:focus-visible { background: var(--color-brand-tint); }
	.market-cta { margin-top: var(--space-4); }
	.bars { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 14px; }
	.bar-label { display: flex; justify-content: space-between; gap: 8px; font-size: 0.9375rem; margin-bottom: 5px; }
	.bar-label .muted { white-space: nowrap; }
	.track { height: 10px; border-radius: 999px; background: var(--color-muted); overflow: hidden; }
	.fill { height: 100%; border-radius: 999px; transition: width 0.4s ease; }
	.top-skills { margin-top: var(--space-5); padding-top: var(--space-4); border-top: 1px solid var(--color-border); }
	.label { display: block; font-size: 0.8125rem; font-weight: 600; color: var(--color-muted-foreground); margin-bottom: 8px; }
	.asof { margin-top: var(--space-4); }
	.state { display: flex; flex-direction: column; align-items: center; gap: 8px; text-align: center; padding: var(--space-5) var(--space-3); color: var(--color-muted-foreground); }
	.state h3 { color: var(--color-foreground); }

	.closing { display: flex; justify-content: space-between; align-items: center; gap: var(--space-5); padding-block: 68px 78px; border-top: 1px solid var(--landing-border); }
	.closing .section-title { max-width: 560px; margin-block: 4px 12px; }
	.closing .cta { flex: none; }

	.foot { border-top: 1px solid var(--color-border); background: var(--color-card); }
	.foot-inner { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: var(--space-4); padding-block: 31px; }
	.foot-inner strong { font-size: 0.9375rem; }
	.foot nav { gap: 24px; }
	.foot a { color: var(--color-muted-foreground); text-decoration: none; font-size: 0.8125rem; font-weight: 600; }
	.foot a:hover { color: var(--color-primary); }

	@media (prefers-color-scheme: dark) {
		main { --landing-bg: var(--color-background); --landing-band: var(--color-muted); --landing-ink: var(--color-foreground); --landing-muted: var(--color-muted-foreground); --landing-border: var(--color-border); --landing-blue: var(--color-primary); --landing-on-blue: var(--color-on-primary); }
		.icon[data-tone='green'] { color: #80d8ba; }
		.icon[data-tone='purple'] { color: #c4a8f8; }
		.icon[data-tone='amber'] { color: #eebd80; }
		.icon[data-tone='teal'] { color: #87d0df; }
	}
	@media (min-width: 701px) and (max-width: 900px) { .features .grid { grid-template-columns: repeat(3, minmax(0, 1fr)); } }
	@media (max-width: 850px) {
		.hero { grid-template-columns: 1fr; gap: 36px; padding-block: 54px 72px; }
		.copy { max-width: 640px; }
		.explorer { max-width: 600px; }
		.explorer::before { right: -9px; bottom: -12px; }
		.cluster-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); }
		.career-head, .closing { align-items: flex-start; }
	}
	@media (max-width: 700px) {
		.features, .career-section, .market, .closing { padding-block: 44px; }
		.feature { min-height: 0; padding: 20px; }
		.career-head, .closing { flex-direction: column; }
		.market { grid-template-columns: 1fr; }
		.cluster-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
		.cluster-tile { min-height: 120px; padding: 14px; }
		.explorer-body, .snapshot { padding: var(--space-4); }
	}
</style>
