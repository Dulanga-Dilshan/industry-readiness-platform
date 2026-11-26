<script lang="ts">
	import { page } from '$app/state';
	import { auth } from '$lib/auth.svelte';
	import { chat } from '$lib/chat.svelte';
	import { profileStore } from '$lib/profile.svelte';
	import { Compass, LayoutDashboard, Briefcase, Sparkles, UserRound, LogOut, Shield } from '@lucide/svelte';

	let { children } = $props();

	const tabs = [
		{ href: '/dashboard', label: 'Dashboard', icon: LayoutDashboard },
		{ href: '/jobs', label: 'Jobs', icon: Briefcase },
		{ href: '/advisor', label: 'Advisor', icon: Sparkles }
	];
	const isActive = (h: string) => page.url.pathname === h || page.url.pathname.startsWith(h + '/');

	async function signOut() {
		chat.reset();
		profileStore.reset();
		await auth.logout();
	}
</script>

<header class="topbar">
	<div class="topbar-inner">
		<a href="/dashboard" class="brand"><Compass size={22} aria-hidden="true" /> Readiness</a>

		<nav aria-label="Main" class="tabs">
			{#each tabs as t (t.href)}
				<a href={t.href} class="tab" aria-current={isActive(t.href) ? 'page' : undefined}>
					<t.icon size={18} aria-hidden="true" /> {t.label}
				</a>
			{/each}
		</nav>

		<div class="row" style="gap:4px">
			{#if auth.user?.role === 'admin'}
				<a href="/admin/data" class="btn btn-ghost btn-sm" aria-current={isActive('/admin') ? 'page' : undefined}>
					<Shield size={16} aria-hidden="true" /> Admin
				</a>
			{/if}
			<a href="/profile" class="btn btn-ghost btn-sm" aria-current={isActive('/profile') ? 'page' : undefined}>
				<UserRound size={16} aria-hidden="true" /> <span class="email">{auth.user?.email}</span>
			</a>
			<button class="btn btn-ghost btn-sm btn-icon" onclick={signOut} aria-label="Sign out" title="Sign out">
				<LogOut size={16} aria-hidden="true" />
			</button>
		</div>
	</div>
</header>

<main>{@render children()}</main>

<style>
	.topbar { position: sticky; top: 0; z-index: 10; background: var(--color-card); border-bottom: 1px solid var(--color-border); }
	.topbar-inner { max-width: 1200px; margin: 0 auto; padding: 0 var(--space-5); height: 56px; display: flex; align-items: center; gap: var(--space-5); }
	.brand { display: inline-flex; align-items: center; gap: 8px; font-weight: 700; font-size: 1.0625rem; color: var(--color-foreground); text-decoration: none; }
	.tabs { display: flex; gap: 4px; flex: 1; height: 100%; }
	.tab { display: inline-flex; align-items: center; gap: 8px; padding: 0 14px; height: 100%; color: var(--color-muted-foreground); text-decoration: none; font-weight: 500; border-bottom: 2px solid transparent; transition: color 0.15s ease, border-color 0.15s ease; }
	.tab:hover { color: var(--color-foreground); }
	.tab[aria-current='page'] { color: var(--color-primary); border-bottom-color: var(--color-primary); }
	.email { max-width: 180px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
	a[aria-current='page'].btn { background: var(--color-muted); }
</style>
