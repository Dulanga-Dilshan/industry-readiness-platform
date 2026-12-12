<script lang="ts">
	import { goto } from '$app/navigation';
	import { api } from '$lib/api';
	import { auth } from '$lib/auth.svelte';
	import { ApiError } from '$lib/errors';
	import { academicPayload, academicSelection } from '$lib/academic-profile';
	import AcademicFields from '$lib/components/AcademicFields.svelte';
	import { profileStore } from '$lib/profile.svelte';

	let academic = $state(academicSelection());
	let step = $state<'study' | 'account'>('study');
	let email = $state('');
	let password = $state('');
	let error = $state('');
	let busy = $state(false);

	async function submit(e: SubmitEvent) {
		e.preventDefault();
		error = '';
		if (step === 'study') {
			if (academic.university === 'other' && !academic.universityName.trim()) {
				error = 'Enter your university name.';
				return;
			}
			step = 'account';
			return;
		}
		busy = true;
		try {
			await api('/auth/register', {
				body: { email: email.trim(), password, ...academicPayload(academic) }, anonymous: true
			});
			await auth.login(email.trim(), password);
			if (auth.user) await profileStore.ensure(auth.user.id);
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
		<ol class="steps" aria-label="Registration progress">
			<li aria-current={step === 'study' ? 'step' : undefined}>Study details</li>
			<li aria-current={step === 'account' ? 'step' : undefined}>Account</li>
		</ol>
		<h1>Create account</h1>
		<p class="muted small" style="margin-top:4px">
			{step === 'study' ? 'Choose your study details and career interests.' : 'Enter the email and password you’ll use to sign in.'}
		</p>
	</div>
	{#if error}<div class="alert alert-error" role="alert">{error}</div>{/if}
	{#if step === 'study'}
		<AcademicFields bind:selection={academic} requireSelection />
		<button class="btn btn-primary">Continue</button>
	{:else}
	<div class="field">
		<label for="email">Email</label>
		<input id="email" class="input" type="email" autocomplete="email" required bind:value={email} />
	</div>
	<div class="field">
		<label for="password">Password</label>
		<input id="password" class="input" type="password" autocomplete="new-password" minlength="8" maxlength="128" required bind:value={password} aria-describedby="pw-hint" />
		<span id="pw-hint" class="hint">8 to 128 characters</span>
	</div>
	<div class="actions">
		<button type="button" class="btn" disabled={busy} onclick={() => { step = 'study'; error = ''; }}>Back</button>
		<button class="btn btn-primary" disabled={busy}>{busy ? 'Creating account…' : 'Create account'}</button>
	</div>
	{/if}
	<p class="small muted" style="text-align:center">Already registered? <a href="/login">Log in</a></p>
</form>

<style>
	.steps { display: grid; grid-template-columns: 1fr 1fr; gap: var(--space-2); padding: 0; margin: 0 0 var(--space-4); list-style: none; }
	.steps li { border-bottom: 2px solid var(--color-border); padding-bottom: var(--space-2); font-size: 0.875rem; }
	.steps li[aria-current='step'] { border-color: var(--color-accent); font-weight: 700; }
	.actions { display: grid; grid-template-columns: auto 1fr; gap: var(--space-2); }
</style>
