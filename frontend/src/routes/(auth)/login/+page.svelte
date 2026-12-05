<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { auth } from '$lib/auth.svelte';
	import { ApiError } from '$lib/errors';

	let email = $state('');
	let password = $state('');
	let error = $state('');
	let busy = $state(false);

	async function submit(e: SubmitEvent) {
		e.preventDefault();
		error = '';
		busy = true;
		try {
			await auth.login(email.trim(), password);
			const next = page.url.searchParams.get('next');
			await goto(auth.user?.role === 'admin' ? '/admin' : next && next.startsWith('/') && !next.startsWith('//') ? next : '/');
		} catch (err) {
			error =
				err instanceof ApiError
					? err.status === 429
						? `Too many attempts. Try again in ${err.retryAfter ?? 60} seconds.`
						: err.message
					: 'Could not log in.';
		} finally {
			busy = false;
		}
	}
</script>

<svelte:head><title>Log in · Industry Readiness</title></svelte:head>

<form class="stack" onsubmit={submit}>
	<div>
		<h1>Log in</h1>
		<p class="muted small" style="margin-top:4px">Welcome back. Continue to your advisor and profile.</p>
	</div>
	{#if page.url.searchParams.has('next')}
		<div class="alert small" role="status">Please log in to continue.</div>
	{/if}
	{#if error}<div class="alert alert-error" role="alert">{error}</div>{/if}
	<div class="field">
		<label for="email">Email</label>
		<input id="email" class="input" type="email" autocomplete="email" required bind:value={email} />
	</div>
	<div class="field">
		<label for="password">Password</label>
		<input id="password" class="input" type="password" autocomplete="current-password" required bind:value={password} />
	</div>
	<button class="btn btn-primary" disabled={busy}>{busy ? 'Logging in…' : 'Log in'}</button>
	<p class="small muted" style="text-align:center">New here? <a href="/register">Create account</a></p>
</form>
