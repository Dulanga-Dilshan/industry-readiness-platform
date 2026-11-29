<script lang="ts">
	import { goto } from '$app/navigation';
	import { api } from '$lib/api';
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
			await api('/auth/register', { body: { email: email.trim(), password }, anonymous: true });
			await auth.login(email.trim(), password);
			await goto('/profile?welcome=1');
		} catch (err) {
			error = err instanceof ApiError ? err.message : 'Could not create the account.';
		} finally {
			busy = false;
		}
	}
</script>

<svelte:head><title>Create account · Industry Readiness</title></svelte:head>

<form class="stack" onsubmit={submit}>
	<div>
		<h1>Create account</h1>
		<p class="muted small" style="margin-top:4px">Save your skills and get personalised career guidance.</p>
	</div>
	{#if error}<div class="alert alert-error" role="alert">{error}</div>{/if}
	<div class="field">
		<label for="email">Email</label>
		<input id="email" class="input" type="email" autocomplete="email" required bind:value={email} />
	</div>
	<div class="field">
		<label for="password">Password</label>
		<input id="password" class="input" type="password" autocomplete="new-password" minlength="8" maxlength="128" required bind:value={password} aria-describedby="pw-hint" />
		<span id="pw-hint" class="hint">8 to 128 characters</span>
	</div>
	<button class="btn btn-primary" disabled={busy}>{busy ? 'Creating account…' : 'Create account'}</button>
	<p class="small muted" style="text-align:center">Already registered? <a href="/login">Log in</a></p>
</form>
