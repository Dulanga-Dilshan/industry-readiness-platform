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
			await goto(next && next.startsWith('/') && !next.startsWith('//') ? next : '/dashboard');
		} catch (err) {
			error =
				err instanceof ApiError
					? err.status === 429
						? `Too many attempts. Try again in ${err.retryAfter ?? 60} seconds.`
						: err.message
					: 'Could not sign in.';
		} finally {
			busy = false;
		}
	}
</script>

<svelte:head><title>Sign in · Industry Readiness</title></svelte:head>

<form class="stack" onsubmit={submit}>
	<h2>Sign in</h2>
	{#if error}<div class="alert alert-error" role="alert">{error}</div>{/if}
	<div class="field">
		<label for="email">Email</label>
		<input id="email" class="input" type="email" autocomplete="email" required bind:value={email} />
	</div>
	<div class="field">
		<label for="password">Password</label>
		<input id="password" class="input" type="password" autocomplete="current-password" required bind:value={password} />
	</div>
	<button class="btn btn-primary" disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}</button>
	<p class="small muted">No account? <a href="/register">Create one</a></p>
</form>
