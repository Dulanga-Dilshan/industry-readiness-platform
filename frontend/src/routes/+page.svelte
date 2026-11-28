<script lang="ts">
	import { onMount } from 'svelte';
	import { auth } from '$lib/auth.svelte';
	import { Compass, LayoutDashboard, Briefcase, Sparkles, ArrowRight } from '@lucide/svelte';

	// Silent session restore: only calls the server if this browser has signed in before.
	let ready = $state(false);
	onMount(async () => {
		await auth.init();
		ready = true;
	});

	const features = [
		{ icon: LayoutDashboard, title: 'Market dashboard', text: 'See which job clusters and skills employers are asking for, and how demand is changing over time.' },
		{ icon: Briefcase, title: 'Live job board', text: 'Browse current postings, filter by skill, and see at a glance which skills you already have.' },
		{ icon: Sparkles, title: 'Career advisor', text: 'Ask questions about roles and skills. Answers are grounded in the same market data.' }
	];
</script>

<svelte:head><title>Industry Readiness: know what the market wants</title></svelte:head>

<header class="top">
	<div class="inner">
		<a href="/" class="brand"><Compass size={22} aria-hidden="true" /> Readiness</a>
		<span class="spacer"></span>
		{#if auth.user}
			<a class="btn btn-primary" href="/dashboard">Open dashboard <ArrowRight size={16} aria-hidden="true" /></a>
		{:else}
			<a class="btn btn-ghost" href="/login">Sign in</a>
			<a class="btn btn-primary" href="/register">Create account</a>
		{/if}
	</div>
</header>

<main>
	<section class="hero">
		<h1>Know what the job market wants, before you graduate.</h1>
		<p class="lead">Industry Readiness turns live job postings into a clear picture of the skills you should build next, and an advisor to help you plan.</p>
		<div class="row" style="justify-content:center">
			{#if auth.user}
				<a class="btn btn-primary" href="/dashboard">Go to your dashboard <ArrowRight size={16} aria-hidden="true" /></a>
			{:else}
				<a class="btn btn-primary" href="/register">Get started, it's free</a>
				<a class="btn" href="/login">I already have an account</a>
			{/if}
		</div>
	</section>

	<section class="features">
		{#each features as f (f.title)}
			<div class="card">
				<f.icon size={24} color="var(--color-primary)" aria-hidden="true" />
				<h2 style="margin:10px 0 6px">{f.title}</h2>
				<p class="muted">{f.text}</p>
			</div>
		{/each}
	</section>
</main>

<style>
	.top { border-bottom: 1px solid var(--color-border); background: var(--color-card); }
	.inner { max-width: 1100px; margin: 0 auto; padding: 0 var(--space-5); height: 60px; display: flex; align-items: center; gap: var(--space-3); }
	.brand { display: inline-flex; align-items: center; gap: 8px; font-weight: 700; font-size: 1.0625rem; color: var(--color-foreground); text-decoration: none; }
	main { max-width: 1100px; margin: 0 auto; padding: 0 var(--space-5) var(--space-6); }
	.hero { text-align: center; padding: 88px 0 64px; max-width: 760px; margin: 0 auto; }
	.hero h1 { font-size: clamp(2rem, 4.5vw, 3rem); line-height: 1.15; font-weight: 700; letter-spacing: -0.01em; }
	.lead { margin: var(--space-4) 0 var(--space-5); font-size: 1.125rem; color: var(--color-muted-foreground); }
	.features { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: var(--space-4); }
	@media (max-width: 800px) { .features { grid-template-columns: 1fr; } .hero { padding: 48px 0 40px; } }
</style>
