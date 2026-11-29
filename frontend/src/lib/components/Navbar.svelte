<script lang="ts">
	import { page } from '$app/state';
	import { auth } from '$lib/auth.svelte';
	import Logo from './Logo.svelte';
	import { UserRound, Shield, LogOut, ChevronDown } from '@lucide/svelte';

	const links = [
		{ href: '/market-performance', label: 'Market Performance' },
		{ href: '/jobs', label: 'Jobs' },
		{ href: '/advisor', label: 'AI Advisor' },
		{ href: '/community', label: 'Community' }
	];
	const isActive = (h: string) => page.url.pathname === h || page.url.pathname.startsWith(h + '/');

	let open = $state(false);
	const name = $derived((auth.user?.email ?? '').split('@')[0]);
	const redirectBack = $derived(page.url.pathname === '/' || page.url.pathname.startsWith('/login') || page.url.pathname.startsWith('/register') ? '' : `?next=${encodeURIComponent(page.url.pathname + page.url.search)}`);
</script>

<svelte:window onclick={() => (open = false)} onkeydown={(e) => { if (e.key === 'Escape') open = false; }} />

<header class="nav">
	<div class="inner">
		<a href="/" class="home" aria-label="Industry Readiness home"><Logo size={34} label /></a>

		<nav aria-label="Main" class="links">
			{#each links as l (l.href)}
				<a href={l.href} class="link" aria-current={isActive(l.href) ? 'page' : undefined}>{l.label}</a>
			{/each}
		</nav>

		<div class="actions">
			{#if auth.user}
				<div class="acct">
					<button class="acct-btn" aria-haspopup="menu" aria-expanded={open} onclick={(e) => { e.stopPropagation(); open = !open; }}>
						<span class="avatar" aria-hidden="true">{(name[0] ?? '?').toUpperCase()}</span>
						<span class="who">{name}</span>
						<ChevronDown size={16} aria-hidden="true" />
					</button>
					{#if open}
						<div class="menu" role="menu" tabindex="-1" onclick={(e) => e.stopPropagation()} onkeydown={() => {}}>
							<div class="menu-head"><strong>{name}</strong><span>{auth.user.role === 'admin' ? 'Administrator' : 'Student'}</span></div>
							<a href="/profile" role="menuitem"><UserRound size={16} aria-hidden="true" /> Profile</a>
							{#if auth.user.role === 'admin'}<a href="/admin" role="menuitem" onclick={() => (open = false)}><Shield size={16} aria-hidden="true" /> Admin</a>{/if}
							<button role="menuitem" onclick={() => auth.logout()}><LogOut size={16} aria-hidden="true" /> Log out</button>
						</div>
					{/if}
				</div>
			{:else}
				<a class="btn btn-outline" href="/login{redirectBack}">Log in</a>
				<a class="btn btn-primary" href="/register">Create account</a>
			{/if}
		</div>
	</div>
</header>

<style>
	.nav { position: sticky; top: 0; z-index: 50; height: var(--nav-h); background: var(--color-card); border-bottom: 1px solid var(--color-border); }
	.inner { height: 100%; max-width: 1180px; margin: 0 auto; padding: 0 var(--space-5); display: flex; align-items: center; gap: var(--space-5); }
	.home { text-decoration: none; display: inline-flex; }
	.links { display: flex; gap: 4px; min-width: 0; height: 100%; margin-left: auto; }
	.link { display: inline-flex; align-items: center; padding: 0 16px; height: 100%; color: var(--color-muted-foreground); text-decoration: none; font-size: 0.875rem; font-weight: 600; white-space: nowrap; }
	.link:hover { color: var(--color-foreground); }
	.link[aria-current='page'] { color: var(--color-primary); text-decoration: underline; text-underline-offset: 3px; }
	.actions { display: flex; flex: none; align-items: center; justify-content: flex-end; gap: var(--space-2); }
	.actions > a { min-height: 44px; border-radius: 10px; font-size: 0.875rem; font-weight: 600; white-space: nowrap; }
	.actions > .btn-outline { border-color: var(--color-border); color: var(--color-foreground); }

	@media (prefers-color-scheme: light) {
		.actions > .btn-primary { background: #2453bd; border-color: #2453bd; }
		.actions > .btn-primary:hover { background: #1d459f; border-color: #1d459f; }
	}

	@media (max-width: 900px) {
		.inner { display: grid; grid-template-columns: minmax(0, 1fr) auto; grid-template-rows: 44px minmax(0, 1fr); gap: 0 8px; padding: 4px 16px 0; }
		.links { grid-row: 2; grid-column: 1 / -1; width: 100%; overflow-x: auto; }
		.link { flex: none; padding-inline: 8px; font-size: 0.8125rem; }
		.link:first-child { margin-left: auto; }
		.actions > a { min-height: 36px; padding-inline: 10px; font-size: 0.8125rem; }
	}
	@media (max-width: 370px) { .home :global(.word) { display: none; } }

	.acct { position: relative; }
	.acct-btn { display: inline-flex; align-items: center; gap: 10px; padding: 4px 10px 4px 4px; border: 1px solid var(--color-border); border-radius: 999px; background: var(--color-card); color: var(--color-muted-foreground); font: inherit; cursor: pointer; transition: background-color 0.15s ease; }
	.acct-btn:hover { background: var(--color-muted); }
	.avatar { width: 30px; height: 30px; border-radius: 50%; display: grid; place-items: center; background: var(--color-primary); color: var(--color-on-primary); font-weight: 600; font-size: 0.875rem; }
	.who { color: var(--color-foreground); font-weight: 500; font-size: 0.9375rem; max-width: 140px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
	.menu { position: absolute; right: 0; top: calc(100% + 8px); min-width: 220px; padding: 6px; background: var(--color-card); border: 1px solid var(--color-border); border-radius: 12px; box-shadow: 0 8px 28px rgb(0 0 0 / 0.12); }
	.menu-head { display: flex; flex-direction: column; padding: 8px 10px 10px; border-bottom: 1px solid var(--color-border); margin-bottom: 4px; }
	.menu-head span { font-size: 0.8125rem; color: var(--color-muted-foreground); }
	.menu a, .menu button { display: flex; align-items: center; gap: 10px; width: 100%; height: 38px; padding: 0 10px; border: 0; border-radius: 8px; background: transparent; font: inherit; font-size: 0.9375rem; color: var(--color-foreground); text-decoration: none; cursor: pointer; text-align: left; }
	.menu a:hover, .menu button:hover { background: var(--color-muted); }
</style>
