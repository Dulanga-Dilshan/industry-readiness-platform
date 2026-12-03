<script lang="ts">
	import { onMount, tick } from 'svelte';
	import { Download, Eye, FileText, Trash2, Upload, X } from '@lucide/svelte';
	import { api, apiResponse, ApiError } from '$lib/api';
	import { API_BASE } from '$lib/config';

	type SavedCV = {
		id: string;
		filename: string;
		size_bytes: number;
		created_at: string;
		download_url: string;
	};

	type CVList = { items: SavedCV[]; upload_url: string; max_files: number; max_file_bytes: number };
	let cvs = $state<CVList>();
	let file = $state<File>();
	let fileInput = $state<HTMLInputElement>();
	let uploadButton = $state<HTMLButtonElement>();
	let loading = $state(true);
	let busy = $state(false);
	let error = $state('');
	let status = $state('');
	let pendingDelete = $state<SavedCV>();
	let dialog: HTMLDialogElement;
	let heading: HTMLHeadingElement;
	let previewDialog: HTMLDialogElement;
	let preview = $state<SavedCV>();
	let previewUrl = $state('');
	let previewError = $state('');
	let previewSupported = $state(true);
	let previewRequest: AbortController | undefined;
	let atLimit = $derived(cvs !== undefined && cvs.items.length >= cvs.max_files);
	const dateFormat = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' });
	const showError = (err: unknown, fallback: string) => err instanceof ApiError ? err.message : fallback;

	async function load() {
		loading = true;
		error = '';
		clearSelectedFile();
		try {
			cvs = await api<CVList>('/me/cvs');
		} catch (err) {
			error = showError(err, 'Could not load your CVs.');
		} finally {
			loading = false;
		}
	}

	onMount(() => {
		void load();
		return clearPreview;
	});

	function clearSelectedFile() {
		file = undefined;
		if (fileInput) fileInput.value = '';
	}

	function selectFile() {
		file = fileInput?.files?.[0];
		error = '';
		status = '';
		uploadButton?.focus();
	}

	function cancelSelection() {
		clearSelectedFile();
		error = '';
		status = '';
		uploadButton?.focus();
	}

	async function upload(event: SubmitEvent) {
		event.preventDefault();
		if (!cvs || !file || atLimit || busy) return;
		error = '';
		status = '';
		if (!file.name.toLowerCase().endsWith('.pdf')) {
			error = 'Choose a PDF file.';
			return;
		}
		if (file.size > cvs.max_file_bytes) {
			error = `Choose a PDF no larger than ${cvs.max_file_bytes / 1024 ** 2} MB.`;
			return;
		}
		busy = true;
		status = 'Uploading CV…';
		try {
			const response = await apiResponse(`${API_BASE}${cvs.upload_url}`, {
				method: 'POST',
				headers: { 'X-CV-Filename': encodeURIComponent(file.name) },
				body: file.slice(0, file.size, 'application/pdf')
			});
			const uploaded: SavedCV = await response.json();
			cvs.items = [uploaded, ...cvs.items];
			clearSelectedFile();
			status = 'CV uploaded.';
		} catch (err) {
			if (err instanceof ApiError && err.code === 'cv_limit_reached') await load();
			status = '';
			error = showError(err, 'Could not upload your CV.');
		} finally {
			busy = false;
		}
	}

	async function fetchPdf(cv: SavedCV, signal?: AbortSignal) {
		const response = await apiResponse(`${API_BASE}${cv.download_url}`, { signal });
		return response.blob();
	}

	function clearPreview() {
		previewRequest?.abort();
		previewRequest = undefined;
		if (previewUrl) URL.revokeObjectURL(previewUrl);
		previewUrl = '';
		preview = undefined;
		previewError = '';
	}

	async function view(cv: SavedCV) {
		clearPreview();
		preview = cv;
		previewSupported = navigator.pdfViewerEnabled !== false;
		const request = new AbortController();
		previewRequest = request;
		previewDialog.showModal();
		try {
			const pdf = await fetchPdf(cv, request.signal);
			if (!request.signal.aborted) previewUrl = URL.createObjectURL(pdf);
		} catch (err) {
			if (!request.signal.aborted) previewError = showError(err, 'Could not open this CV.');
		}
	}

	async function download(cv: SavedCV) {
		busy = true;
		error = '';
		status = '';
		try {
			const url = URL.createObjectURL(await fetchPdf(cv));
			const link = document.createElement('a');
			link.href = url;
			link.download = cv.filename;
			link.click();
			setTimeout(() => URL.revokeObjectURL(url), 1000);
		} catch (err) {
			error = showError(err, 'Could not download your CV.');
		} finally {
			busy = false;
		}
	}

	async function remove() {
		if (!pendingDelete || !cvs || busy) return;
		const { id } = pendingDelete;
		busy = true;
		error = '';
		status = '';
		try {
			await api(`/me/cvs/${id}`, { method: 'DELETE' });
			cvs.items = cvs.items.filter((cv) => cv.id !== id);
			status = 'CV deleted.';
		} catch (err) {
			if (err instanceof ApiError && err.status === 404) await load();
			error = showError(err, 'Could not delete your CV.');
		} finally {
			busy = false;
			dialog.close();
		}
		if (!cvs?.items.some((cv) => cv.id === id)) {
			await tick();
			heading.focus();
		}
	}
</script>

<section class="card stack cvs" aria-labelledby="cvs-title">
	<header class="cv-header">
		<h2 id="cvs-title" tabindex="-1" bind:this={heading}>Your CVs</h2>
		{#if cvs && !loading}
			<span class="cv-count">{cvs.items.length} of {cvs.max_files} saved</span>
		{/if}
	</header>
	{#if error}<p class="alert alert-error" role="alert">{error}</p>{/if}
	{#if status}<p class="small" role="status">{status}</p>{/if}
	{#if loading}
		<p class="muted small" role="status">Loading your CVs…</p>
	{:else if cvs}
		{#if cvs.items.length}
			<ul class="cv-list">
				{#each cvs.items as cv (cv.id)}
					<li class="cv-row">
						<div class="file-summary">
							<span class="file-icon"><FileText size={20} aria-hidden="true" /></span>
							<div class="file-details">
								<div class="file-name">{cv.filename}</div>
								<div class="small muted">{dateFormat.format(new Date(cv.created_at))} · {Math.ceil(cv.size_bytes / 1024)} KB</div>
							</div>
						</div>
						<div class="cv-actions">
							<button class="btn btn-sm view-button" disabled={busy} onclick={() => view(cv)} aria-label={`View ${cv.filename}`} aria-haspopup="dialog"><Eye size={16} aria-hidden="true" /> View</button>
							<button class="btn btn-sm btn-ghost" disabled={busy} onclick={() => download(cv)} aria-label={`Download ${cv.filename}`}><Download size={16} aria-hidden="true" /> Download</button>
							<button class="btn btn-sm btn-ghost delete-button" disabled={busy} onclick={() => { pendingDelete = cv; dialog.showModal(); }} aria-label={`Delete ${cv.filename}`} aria-haspopup="dialog"><Trash2 size={16} aria-hidden="true" /> Delete</button>
						</div>
					</li>
				{/each}
			</ul>
		{/if}
		{#if atLimit}
			<p class="muted small">Delete a saved CV to upload another.</p>
		{:else}
			<form class="stack-sm" onsubmit={upload}>
				<input type="file" accept=".pdf,application/pdf" hidden bind:this={fileInput} onchange={selectFile} />
				<button
					class="btn upload-panel"
					class:has-file={!!file}
					type={file ? 'submit' : 'button'}
					disabled={busy}
					aria-label={file ? `Upload ${file.name}` : 'Choose PDF'}
					aria-describedby="cv-upload-hint"
					bind:this={uploadButton}
					onclick={file ? undefined : () => fileInput?.click()}
				>
					<span class="file-summary">
						<span class="file-icon upload-icon"><Upload size={19} aria-hidden="true" /></span>
						<span class="file-details">
							<span class="file-name">{file?.name ?? 'Upload a CV'}</span>
							<span class="small muted" id="cv-upload-hint">PDF · {file ? `${Math.ceil(file.size / 1024)} KB` : `Up to ${cvs.max_file_bytes / 1024 ** 2} MB`}</span>
						</span>
					</span>
					<span class="upload-action">{file ? 'Upload CV' : 'Choose PDF'}</span>
				</button>
				{#if file}
					<div class="cv-actions upload-options">
						<button class="btn btn-sm btn-ghost" type="button" disabled={busy} onclick={() => fileInput?.click()}>Change file</button>
						<button class="btn btn-sm btn-ghost" type="button" disabled={busy} onclick={cancelSelection}>Cancel</button>
					</div>
				{/if}
			</form>
		{/if}
	{:else}
		<div><button class="btn" onclick={load}>Retry</button></div>
	{/if}
</section>

<dialog class="cv-dialog preview-dialog" bind:this={previewDialog} aria-labelledby="cv-preview-title" onclose={clearPreview}>
	<div class="preview-layout">
		<header class="preview-header">
			<div class="file-summary">
				<span class="file-icon"><FileText size={20} aria-hidden="true" /></span>
				<h2 id="cv-preview-title" class="file-name">{preview?.filename ?? 'CV preview'}</h2>
			</div>
			<div class="cv-actions">
				{#if previewUrl && preview}
					<a class="btn btn-sm" href={previewUrl} download={preview.filename}><Download size={16} aria-hidden="true" /> Download</a>
				{/if}
				<button class="btn btn-icon btn-ghost" aria-label="Close preview" onclick={() => previewDialog.close()}><X size={20} aria-hidden="true" /></button>
			</div>
		</header>
		{#if previewError}
			<div class="preview-message" role="alert">{previewError}</div>
		{:else if !previewUrl}
			<div class="preview-message" role="status">Loading preview…</div>
		{:else if previewSupported}
			<iframe title={`Preview of ${preview?.filename ?? 'CV'}`} src={previewUrl}></iframe>
		{:else}
			<div class="preview-message">Use Download to open this PDF on your device.</div>
		{/if}
	</div>
</dialog>

<dialog class="cv-dialog" bind:this={dialog} aria-labelledby="cv-delete-title" oncancel={(event) => { if (busy) event.preventDefault(); }}>
	<div class="stack">
		<h2 id="cv-delete-title">Delete CV?</h2>
		<p class="small muted">This will permanently delete <strong class="file-name">{pendingDelete?.filename}</strong>.</p>
		<div class="row" style="justify-content:flex-end">
			<button class="btn" disabled={busy} onclick={() => dialog.close()}>Cancel</button>
			<button class="btn btn-danger" disabled={busy} onclick={remove}>{busy ? 'Deleting…' : 'Delete CV'}</button>
		</div>
	</div>
</dialog>

<style>
	.cvs { margin-top: var(--space-5); }
	.cv-header, .cv-row, .upload-panel, .preview-header {
		display: flex; align-items: center; justify-content: space-between; gap: var(--space-3);
	}
	.cv-count {
		border: 1px solid var(--color-border); border-radius: 99px; padding: 3px var(--space-3);
		color: var(--color-muted-foreground); font-size: 0.8125rem; white-space: nowrap;
	}
	.cv-list { list-style: none; padding: 0; margin: 0; display: grid; gap: var(--space-2); }
	.cv-row, .upload-panel { padding: var(--space-3); border-radius: var(--radius); }
	.cv-row { border: 1px solid var(--color-border); }
	.file-summary { display: flex; align-items: center; gap: var(--space-3); min-width: 0; }
	.file-icon {
		flex: none; display: grid; place-items: center; width: 42px; height: 42px;
		border-radius: 10px; color: var(--color-primary); background: var(--color-brand-tint);
	}
	.file-details { min-width: 0; }
	.file-name { font-weight: 600; overflow-wrap: anywhere; }
	.cv-actions { display: flex; flex-wrap: wrap; gap: var(--space-1); flex-shrink: 0; }
	.view-button { color: var(--color-primary); }
	.delete-button { color: var(--color-destructive); }
	.upload-panel {
		width: 100%; text-align: left;
		border: 1px dashed var(--color-primary); background: var(--color-background);
	}
	.upload-panel:hover:not(:disabled), .upload-panel.has-file { background: var(--color-brand-tint); }
	.upload-panel.has-file { border-style: solid; }
	.upload-panel .file-details { display: grid; }
	.upload-action { flex-shrink: 0; color: var(--color-primary); font-size: 0.875rem; font-weight: 600; }
	.upload-options { justify-content: flex-end; }
	.upload-icon { background: var(--color-card); border: 1px solid var(--color-border); }
	.cv-dialog {
		width: min(440px, calc(100% - 24px)); margin: auto; padding: var(--space-5); border: 1px solid var(--color-border);
		border-radius: var(--radius); background: var(--color-card); color: var(--color-foreground);
	}
	.cv-dialog::backdrop { background: rgb(9 12 24 / 0.65); }
	.preview-dialog { width: min(1000px, calc(100% - 24px)); max-height: none; padding: 0; overflow: hidden; }
	.preview-layout { height: min(850px, calc(100dvh - 32px)); display: grid; grid-template-rows: auto minmax(0, 1fr); }
	.preview-header { padding: var(--space-3) var(--space-4); border-bottom: 1px solid var(--color-border); }
	.preview-layout iframe { display: block; width: 100%; height: 100%; border: 0; background: var(--color-background); }
	.preview-message { display: grid; place-items: center; text-align: center; padding: var(--space-4); color: var(--color-muted-foreground); }

	@media (max-width: 620px) {
		.cv-row { align-items: stretch; flex-direction: column; }
		.cv-row .cv-actions { border-top: 1px solid var(--color-border); padding-top: var(--space-2); }
		.cv-row .btn { flex: 1; padding-inline: var(--space-2); }
		.preview-header { padding-inline: var(--space-3); }
		.preview-header .file-icon { display: none; }
	}
</style>
