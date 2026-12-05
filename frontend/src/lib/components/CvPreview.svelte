<script lang="ts">
	import { onDestroy } from 'svelte';
	import { Download, FileText, X } from '@lucide/svelte';
	import { ApiError } from '$lib/api';
	import { fetchCvPdf, type SavedCV } from '$lib/cvs';

	let dialog: HTMLDialogElement;
	let cv = $state<SavedCV>();
	let url = $state('');
	let error = $state('');
	let supported = $state(true);
	let request: AbortController | undefined;

	function clear() {
		request?.abort();
		request = undefined;
		if (url) URL.revokeObjectURL(url);
		url = '';
		cv = undefined;
		error = '';
	}

	export async function open(file: SavedCV) {
		clear();
		cv = file;
		supported = navigator.pdfViewerEnabled !== false;
		const controller = new AbortController();
		request = controller;
		dialog.showModal();
		try {
			const pdf = await fetchCvPdf(file, controller.signal);
			if (!controller.signal.aborted) url = URL.createObjectURL(pdf);
		} catch (err) {
			if (!controller.signal.aborted) error = err instanceof ApiError ? err.message : 'Could not open this CV.';
		}
	}

	onDestroy(clear);
</script>

<dialog bind:this={dialog} aria-label={cv ? `Preview of ${cv.filename}` : 'CV preview'} onclose={clear}>
	<div class="preview-layout">
		<header class="preview-header">
			<h2><FileText size={20} aria-hidden="true" /> {cv?.filename ?? 'CV preview'}</h2>
			<div class="row">
				{#if url && cv}
					<a class="btn btn-sm" href={url} download={cv.filename}><Download size={16} aria-hidden="true" /> Download</a>
				{/if}
				<button class="btn btn-icon btn-ghost" aria-label="Close preview" onclick={() => dialog.close()}><X size={20} aria-hidden="true" /></button>
			</div>
		</header>
		{#if error}
			<div class="preview-message" role="alert">{error}</div>
		{:else if !url}
			<div class="preview-message" role="status">Loading preview…</div>
		{:else if supported}
			<iframe title={`Preview of ${cv?.filename ?? 'CV'}`} src={url}></iframe>
		{:else}
			<div class="preview-message">Use Download to open this PDF on your device.</div>
		{/if}
	</div>
</dialog>

<style>
	dialog {
		width: min(1000px, calc(100% - 24px)); max-height: none; margin: auto; padding: 0; overflow: hidden;
		border: 1px solid var(--color-border); border-radius: var(--radius);
		background: var(--color-card); color: var(--color-foreground);
	}
	dialog::backdrop { background: rgb(9 12 24 / 0.65); }
	.preview-layout { height: min(850px, calc(100dvh - 32px)); display: grid; grid-template-rows: auto minmax(0, 1fr); }
	.preview-header {
		display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between;
		gap: var(--space-2); padding: var(--space-3) var(--space-4); border-bottom: 1px solid var(--color-border);
	}
	.preview-header h2 { overflow-wrap: anywhere; }
	iframe { display: block; width: 100%; height: 100%; border: 0; background: var(--color-background); }
	.preview-message { display: grid; place-items: center; text-align: center; padding: var(--space-4); color: var(--color-muted-foreground); }
</style>
