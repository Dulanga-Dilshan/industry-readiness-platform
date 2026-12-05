<script lang="ts">
	import { api, ApiError } from '$lib/api';
	import { goto } from '$app/navigation';
	import { auth } from '$lib/auth.svelte';
	import { chat } from '$lib/chat.svelte';
	import CvPreview from '$lib/components/CvPreview.svelte';
	import type { CVComparison, CVList } from '$lib/cvs';
	import { resource } from '$lib/resource.svelte';
	import type { Job } from '$lib/types';
	import { Eye, FileText, GitCompareArrows, X } from '@lucide/svelte';

	let { job = $bindable() }: { job: Job | null } = $props();
	let dialog: HTMLDialogElement;
	let preview: CvPreview;
	let source = $state('');
	let cvText = $state('');
	let reportUrl = $state('');
	let error = $state('');
	let busy = $state(false);
	let request: AbortController | undefined;

	const canSave = $derived(auth.user?.role === 'student');
	const saved = resource((signal) => job && canSave
		? api<CVList>('/me/cvs', { signal })
		: undefined);
	const selected = $derived(canSave && !saved.loading && !saved.error
		? saved.data?.items.find((cv) => cv.id === source)
		: undefined);
	const comparisonSource = $derived(selected ? { cv_id: selected.id }
		: source === 'paste' && cvText.trim() ? { cv_text: cvText.trim() } : undefined);

	$effect(() => {
		if (job && !dialog.open) dialog.showModal();
		if (!job && dialog.open) dialog.close();
		return () => request?.abort();
	});

	function close() {
		request?.abort();
		request = undefined;
		job = null;
		source = '';
		cvText = '';
		reportUrl = '';
		error = '';
		busy = false;
	}

	function choose(value: string) {
		source = value;
		reportUrl = '';
		error = '';
	}

	async function compare(event: SubmitEvent) {
		event.preventDefault();
		if (!job?.description?.trim() || !auth.user || busy || !comparisonSource) return;
		const posting = job;
		const userId = auth.user.id;
		const controller = new AbortController();
		request = controller;
		busy = true;
		error = '';
		reportUrl = '';
		try {
			const response = await api<CVComparison>('/advisor/compare-cv', {
				body: { job_key: posting.key, ...comparisonSource },
				signal: controller.signal
			});
			if (controller.signal.aborted || auth.user?.id !== userId) return;
			chat.load(userId);
			reportUrl = `/advisor?c=${chat.addCvComparison(posting, response)}`;
			await goto(reportUrl);
		} catch (err) {
			if (!controller.signal.aborted) {
				error = reportUrl ? 'Your guide is ready. Use the link below to open it.' : err instanceof ApiError ? err.message : 'Could not compare your CV.';
				if (selected && err instanceof ApiError && err.status === 404 && err.code !== 'job_not_found') saved.reload();
			}
		} finally {
			if (request === controller) {
				request = undefined;
				busy = false;
			}
		}
	}
</script>

<dialog bind:this={dialog} aria-labelledby="cmp-title" onclose={close} onclick={(e) => { if (e.target === dialog) dialog.close(); }}>
	{#if job}
		<div class="box stack">
			<div class="row" style="align-items:flex-start">
				<span class="ico"><GitCompareArrows size={22} aria-hidden="true" /></span>
				<div style="flex:1;min-width:0">
					<h2 id="cmp-title">Compare CV</h2>
					<p class="muted small">{job.title} · {job.company}</p>
				</div>
				<button class="btn btn-ghost btn-sm btn-icon" aria-label="Close" onclick={() => dialog.close()}><X size={18} aria-hidden="true" /></button>
			</div>

			{#if !auth.user}
				<p>Log in to compare your CV with this job.</p>
				<div class="row" style="justify-content:flex-end">
					<a class="btn btn-outline" href="/login?next={encodeURIComponent('/jobs?compare=' + encodeURIComponent(job.key))}">Log in</a>
					<a class="btn btn-primary" href="/register">Create account</a>
				</div>
			{:else}
				<form class="stack" onsubmit={compare}>
					<fieldset class="cv-options stack-sm" disabled={busy}>
						<legend>Choose a CV</legend>
						{#if canSave}
							<div class="saved-heading">
								{#if saved.data && !saved.error}
									<span class="hint">{saved.data.items.length} of {saved.data.max_files} saved</span>
								{/if}
								<a class="small" href="/profile#cvs-title" target="_blank" rel="noopener">{saved.data && saved.data.items.length < saved.data.max_files ? 'Upload or manage CVs' : 'Manage saved CVs'} <span class="sr-only">(opens in a new tab)</span></a>
								<button type="button" class="btn btn-sm" onclick={saved.reload} disabled={saved.loading}>Refresh list</button>
							</div>
							{#if saved.loading}
								<p class="hint" role="status">Loading saved CVs…</p>
							{:else if saved.error}
								<p class="hint" role="status">Saved CVs could not be loaded. Refresh the list or paste your CV text.</p>
							{:else if saved.data && !saved.data.items.length}
								<p class="hint">Upload a PDF from your profile to select it here.</p>
							{:else if saved.data}
								{#each saved.data.items as cv (cv.id)}
									<div class="cv-option" class:chosen={source === cv.id}>
										<label class="cv-label">
											<input type="radio" name="cv-source" value={cv.id} checked={source === cv.id} onchange={() => choose(cv.id)} />
											<FileText size={17} aria-hidden="true" />
											<span>{cv.filename}</span>
										</label>
										<button type="button" class="btn btn-sm" aria-label={`View ${cv.filename}`} aria-haspopup="dialog" onclick={() => preview.open(cv)}>
											<Eye size={16} aria-hidden="true" /> View
										</button>
									</div>
								{/each}
							{/if}
						{/if}
						<div class="cv-option" class:chosen={source === 'paste'}>
							<label class="cv-label">
								<input type="radio" name="cv-source" value="paste" checked={source === 'paste'} onchange={() => choose('paste')} />
								<span>Paste CV text</span>
							</label>
						</div>
					</fieldset>
					{#if source === 'paste'}
						<div class="field">
							<label for="cmp-cv-text">CV text</label>
							<textarea id="cmp-cv-text" class="input" rows="6" bind:value={cvText} maxlength={24000} required disabled={busy} oninput={() => { reportUrl = ''; error = ''; }}></textarea>
						</div>
					{/if}
					{#if error}<p class="alert alert-error" role="alert">{error}</p>{/if}
					<div class="row" style="justify-content:flex-end">
						{#if reportUrl}
							<a class="btn btn-primary" href={reportUrl}>Open guide in Advisor</a>
						{:else}
							<button class="btn btn-primary" disabled={busy || !comparisonSource}>{busy ? 'Preparing your guide…' : 'Compare CV'}</button>
						{/if}
					</div>
				</form>
			{/if}
		</div>
	{/if}
</dialog>

<CvPreview bind:this={preview} />

<style>
	dialog { border: 1px solid var(--color-border); border-radius: 16px; background: var(--color-card); color: var(--color-foreground); padding: 0; margin: auto; width: min(560px, 92vw); max-height: 90dvh; }
	dialog::backdrop { background: rgb(0 0 0 / 0.45); }
	.box { padding: var(--space-5); }
	.ico { width: 40px; height: 40px; margin-right: 12px; display: grid; place-items: center; flex: none; border-radius: 10px; background: var(--color-brand-tint); color: var(--color-primary); }
	.cv-options { min-inline-size: 0; border: 0; margin: 0; padding: 0; }
	.cv-options legend { padding: 0 0 var(--space-2); font-weight: 600; }
	.saved-heading { display: flex; align-items: center; flex-wrap: wrap; gap: var(--space-2) var(--space-3); }
	.saved-heading .hint { margin-right: auto; }
	.cv-option { display: flex; align-items: center; gap: var(--space-2); padding: var(--space-2); border: 1px solid var(--color-border); border-radius: 8px; }
	.cv-option.chosen { border-color: var(--color-primary); background: var(--color-brand-tint); }
	.cv-label { flex: 1; min-width: 0; display: flex; align-items: center; gap: var(--space-2); padding: 4px; cursor: pointer; overflow-wrap: anywhere; }
	.cv-label input { flex: none; accent-color: var(--color-primary); }
	.cv-label :global(svg), .cv-option button { flex: none; }
</style>
