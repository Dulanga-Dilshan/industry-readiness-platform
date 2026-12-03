<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { api } from '$lib/api';
	import { auth } from '$lib/auth.svelte';
	import { chat } from '$lib/chat.svelte';
	import { ApiError } from '$lib/errors';
	import { profileStore } from '$lib/profile.svelte';
	import { CLUSTERS, type Profile } from '$lib/types';
	import TagInput from '$lib/components/TagInput.svelte';
	import { Check } from '@lucide/svelte';
	import CvSection from './CvSection.svelte';

	const initial = profileStore.data;
	let semester = $state(initial?.current_semester ?? '');
	let target = $state(initial?.target_cluster ?? '');
	let skills = $state<string[]>([...(initial?.self_assessed_skills ?? [])]);
	let goals = $state<string[]>([...(initial?.goals ?? [])]);
	let constraints = $state<string[]>([...(initial?.constraints ?? [])]);

	let saving = $state(false);
	let saved = $state(false);
	let error = $state('');
	let semesterError = $derived(semester && !/^\d\.\d$/.test(semester) ? 'Use the format year.semester, e.g. 3.2' : '');

	async function save(e: SubmitEvent) {
		e.preventDefault();
		if (semesterError) return;
		saving = true; error = ''; saved = false;
		try {
			await profileStore.save({
				current_semester: semester || null,
				target_cluster: (target || null) as Profile['target_cluster'],
				self_assessed_skills: skills, goals, constraints
			});
			saved = true;
		} catch (err) {
			error = err instanceof ApiError ? err.message : 'Could not save your profile.';
		} finally { saving = false; }
	}

	// account deletion
	let dlg: HTMLDialogElement;
	let confirmText = $state('');
	let deleting = $state(false);
	async function deleteAccount() {
		deleting = true;
		try {
			await api('/me', { method: 'DELETE' });
			chat.purge(); profileStore.reset();
			auth.clear();
			await fetch('/session/logout', { method: 'POST' });
			await goto('/login');
		} catch (err) {
			error = err instanceof ApiError ? err.message : 'Could not delete the account.';
			dlg.close();
		} finally { deleting = false; }
	}
</script>

<svelte:head><title>Profile · Industry Readiness</title></svelte:head>

<div class="page" style="max-width:760px">
	<div class="page-head"><div><h1>Your profile</h1><p>The advisor and dashboard use this to personalise results</p></div></div>

	{#if page.url.searchParams.has('welcome')}
		<div class="alert" style="margin-bottom:var(--space-4)">Welcome! Fill in your profile so the advisor can tailor its answers to you.</div>
	{/if}

	<form class="card stack" onsubmit={save}>
		{#if error}<div class="alert alert-error" role="alert">{error}</div>{/if}
		<div class="grid grid-2">
			<div class="field">
				<label for="sem">Current semester</label>
				<input id="sem" class="input" placeholder="3.2" bind:value={semester} aria-invalid={!!semesterError} aria-describedby="sem-err" />
				<span id="sem-err" class="field-error">{semesterError}</span>
			</div>
			<div class="field">
				<label for="target">Target cluster</label>
				<select id="target" class="input" bind:value={target}>
					<option value="">Not decided</option>
					{#each CLUSTERS as c (c)}<option value={c}>{c}</option>{/each}
				</select>
			</div>
		</div>
		<TagInput label="Skills you have" bind:values={skills} max={50} maxLength={64} placeholder="e.g. Python" />
		<TagInput label="Goals" bind:values={goals} max={10} maxLength={200} placeholder="e.g. Land an internship by December" />
		<TagInput label="Constraints" bind:values={constraints} max={10} maxLength={200} placeholder="e.g. Only remote roles" />
		<div class="row">
			<button class="btn btn-primary" disabled={saving || !!semesterError}>{saving ? 'Saving…' : 'Save profile'}</button>
			{#if saved}<span class="row small" style="color:var(--color-accent);gap:4px" role="status"><Check size={16} aria-hidden="true" /> Saved</span>{/if}
		</div>
	</form>

	{#if auth.user?.role === 'student'}
		<CvSection />
	{/if}

	<section class="card stack" style="margin-top:var(--space-5);border-color:var(--color-destructive)">
		<h2>Delete account</h2>
		<p class="muted small">Permanently removes your account, profile and sessions. This cannot be undone.</p>
		<div><button class="btn btn-danger" onclick={() => { confirmText = ''; dlg.showModal(); }}>Delete my account</button></div>
	</section>
</div>

<dialog bind:this={dlg} aria-labelledby="del-title" class="modal">
	<div class="stack" style="padding:var(--space-5);width:min(440px,90vw)">
		<h2 id="del-title">Delete your account?</h2>
		<p class="small muted">Type <strong>{auth.user?.email}</strong> to confirm.</p>
		<input class="input" aria-label="Confirm email" bind:value={confirmText} />
		<div class="row" style="justify-content:flex-end">
			<button class="btn" onclick={() => dlg.close()}>Cancel</button>
			<button class="btn btn-danger" disabled={confirmText !== auth.user?.email || deleting} onclick={deleteAccount}>{deleting ? 'Deleting…' : 'Delete forever'}</button>
		</div>
	</div>
</dialog>

<style>
	.modal { border: 1px solid var(--color-border); border-radius: var(--radius); background: var(--color-card); color: var(--color-foreground); padding: 0; margin: auto; }
	.modal::backdrop { background: rgb(0 0 0 / 0.45); }
</style>
