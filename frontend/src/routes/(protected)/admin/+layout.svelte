<script lang="ts">
	import { page } from '$app/state';
	import { auth } from '$lib/auth.svelte';
	import Logo from '$lib/components/Logo.svelte';
	import { Activity, ClipboardList, Database, LayoutDashboard, LogOut, MessagesSquare } from '@lucide/svelte';

	let { children } = $props();
	const sections = [
		{ href: '/admin', label: 'Overview', icon: LayoutDashboard, description: 'Service health, platform totals, and recent activity.' },
		{ href: '/admin/data', label: 'Jobs & Data', icon: Database, description: 'Manage job imports, source failures, and collection settings.' },
		{ href: '/admin/advisor', label: 'Advisor Operations', icon: Activity, description: 'Review model availability, usage, and the knowledge index.' },
		{ href: '/admin/community', label: 'Community Operations', icon: MessagesSquare, description: 'Review activity by category and moderate topics and replies.' },
		{ href: '/admin/audit', label: 'Audit Log', icon: ClipboardList, description: 'Review administrative changes and moderation actions.' }
	];
	const current = $derived(sections.find(section => section.href === page.url.pathname) ?? sections[0]);
</script>

<div class="admin-shell">
	<aside class="sidebar">
		<a class="brand" href="/admin" aria-label="Platform Admin overview"><Logo size={32} /><span><strong>Platform Admin</strong><small>Industry Readiness</small></span></a>
		<nav aria-label="Admin sections">
			{#each sections as section (section.href)}
				<a href={section.href} aria-current={current.href === section.href ? 'page' : undefined}><section.icon size={18} aria-hidden="true" /> {section.label}</a>
			{/each}
		</nav>
		<div class="account">
			<span class="hint">Signed in as</span>
			<strong>{auth.user?.email}</strong>
			<button class="btn btn-sm" onclick={() => auth.logout()}><LogOut size={15} aria-hidden="true" /> Log out</button>
		</div>
	</aside>
	<main class="workspace">
		<header class="admin-head">
			<h1>{current.href === '/admin' ? 'Admin dashboard' : current.label}</h1>
			<p>{current.description}</p>
		</header>
		{@render children()}
	</main>
</div>

<style>
	.admin-shell { display: grid; grid-template-columns: 240px minmax(0, 1fr); min-height: 100dvh; }
	.sidebar { position: sticky; top: 0; height: 100dvh; display: flex; flex-direction: column; gap: var(--space-5); padding: var(--space-5) var(--space-4); background: var(--color-card); border-right: 1px solid var(--color-border); }
	.brand { display: flex; align-items: center; gap: var(--space-3); padding: var(--space-2); color: inherit; text-decoration: none; line-height: 1.3; }
	.brand small { display: block; color: var(--color-muted-foreground); }
	nav { display: grid; gap: 4px; }
	nav a { display: flex; align-items: center; gap: var(--space-3); padding: 10px; border-radius: 8px; color: var(--color-muted-foreground); font-size: 0.875rem; font-weight: 600; text-decoration: none; }
	nav a:hover { background: var(--color-muted); color: var(--color-foreground); }
	nav a[aria-current='page'] { background: var(--color-brand-tint); color: var(--color-primary); }
	.account { display: grid; justify-items: start; gap: var(--space-1); min-width: 0; margin-top: auto; padding: var(--space-3) var(--space-2) 0; border-top: 1px solid var(--color-border); }
	.account strong { font-size: 0.875rem; overflow-wrap: anywhere; }
	.account .btn { margin-top: var(--space-2); }
	.workspace { width: 100%; min-width: 0; max-width: 1380px; margin-inline: auto; padding: clamp(20px, 4vw, 48px); }
	.admin-head { margin-bottom: var(--space-5); }
	.admin-head h1 { font-size: clamp(1.65rem, 3.5vw, 2.35rem); }
	.admin-head p { margin-top: 6px; color: var(--color-muted-foreground); }
	@media (max-width: 850px) {
		.admin-shell { grid-template-columns: minmax(0, 1fr); }
		.sidebar { position: static; height: auto; display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, auto); gap: var(--space-2); padding: var(--space-3); border-right: 0; border-bottom: 1px solid var(--color-border); }
		nav { grid-area: 2 / 1 / 3 / -1; display: flex; flex-wrap: wrap; }
		nav a { gap: 5px; padding: 7px; }
		nav a :global(svg) { width: 15px; }
		.account { justify-items: end; margin: 0; padding: 0; border: 0; }
		.account .hint { display: none; }
	}
</style>
