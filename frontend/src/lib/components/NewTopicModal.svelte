<script lang="ts">
	import { goto } from '$app/navigation';
	import { auth } from '$lib/auth.svelte';
	import { ApiError } from '$lib/errors';
	import { CATEGORIES, LIMITS, community, type Category } from '$lib/community';
	import { X, MessageSquarePlus } from '@lucide/svelte';

	let { open = $bindable(), defaultCategory = '' }: { open: boolean; defaultCategory?: Category | '' } = $props();
	let dialog: HTMLDialogElement;
	let title = $state('');
	let body = $state('');
	let category = $state<Category>(CATEGORIES[0]);
	let error = $state('');
	let busy = $state(false);

	$effect(() => {
		if (open && !dialog.open) {
			if (defaultCategory) category = defaultCategory;
			dialog.showModal();
		}
		if (!open && dialog.open) dialog.close();
	});

	async function submit(e: SubmitEvent) {
		e.preventDefault();
		if (busy || !auth.user || !title.trim() || !body.trim()) return;
		busy = true; error = '';
		try {
			const t = await community.createTopic({ title: title.trim(), body: body.trim(), category });
			title = body = '';
			open = false;
			await goto(`/community/${t.id}`);
		} catch (err) {
			error = err instanceof ApiError ? err.message : 'Could not post your discussion.';
		} finally { busy = false; }
	}
</script>

<dialog bind:this={dialog} aria-labelledby="nt-title" onclose={() => (open = false)} onclick={(e) => { if (e.target === dialog) dialog.close(); }}>
	<div class="box">
		<div class="row" style="align-items:flex-start">
			<span class="ico"><MessageSquarePlus size={22} aria-hidden="true" /></span>
			<h2 id="nt-title" style="flex:1">Create discussion</h2>
			<button class="btn btn-ghost btn-sm btn-icon" aria-label="Close" onclick={() => dialog.close()}><X size={18} aria-hidden="true" /></button>
		</div>

		{#if !auth.user}
			<div class="alert" style="margin-top:var(--space-4)"><strong>Log in to start a discussion.</strong> You can read everything without an account.</div>
			<div class="row" style="margin-top:var(--space-4);justify-content:flex-end">
				<a class="btn btn-outline" href="/login?next=/community">Log in</a>
				<a class="btn btn-primary" href="/register">Create account</a>
			</div>
		{:else}
			<form class="stack" style="margin-top:var(--space-4)" onsubmit={submit}>
				{#if error}<div class="alert alert-error" role="alert">{error}</div>{/if}
				<div class="field">
					<label for="nt-cat">Category</label>
					<select id="nt-cat" class="input" bind:value={category}>{#each CATEGORIES as c (c)}<option value={c}>{c}</option>{/each}</select>
				</div>
				<div class="field">
					<label for="nt-t">Title</label>
					<input id="nt-t" class="input" required maxlength={LIMITS.title} placeholder="What do you want to discuss?" bind:value={title} />
				</div>
				<div class="field">
					<label for="nt-b">Details</label>
					<textarea id="nt-b" class="input" rows="6" required maxlength={LIMITS.body} placeholder="Add context, what you've tried, or your question" bind:value={body}></textarea>
					<span class="hint">{body.length}/{LIMITS.body}</span>
				</div>
				<div class="row" style="justify-content:flex-end">
					<button type="button" class="btn" onclick={() => dialog.close()}>Cancel</button>
					<button class="btn btn-primary" disabled={busy || !title.trim() || !body.trim()}>{busy ? 'Posting…' : 'Post discussion'}</button>
				</div>
			</form>
		{/if}
	</div>
</dialog>

<style>
	dialog { border: 1px solid var(--color-border); border-radius: 16px; background: var(--color-card); color: var(--color-foreground); padding: 0; margin: auto; width: min(560px, 92vw); }
	dialog::backdrop { background: rgb(0 0 0 / 0.45); }
	.box { padding: var(--space-5); }
	.ico { width: 40px; height: 40px; margin-right: 12px; display: grid; place-items: center; flex: none; border-radius: 10px; background: var(--color-brand-tint); color: var(--color-primary); }
</style>
