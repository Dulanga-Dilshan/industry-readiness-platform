<script lang="ts">
	import { tick } from 'svelte';
	import { api } from '$lib/api';
	import { chat } from '$lib/chat.svelte';
	import { renderMarkdown } from '$lib/markdown';
	import { resource } from '$lib/resource.svelte';
	import type { ReadyResponse } from '$lib/types';
	import { ArrowUp, Square, RotateCcw, SquarePen, Sparkles, Link as LinkIcon } from '@lucide/svelte';

	const MAX = 2000;
	const PROMPTS = [
		'Which skills should I learn first for a DevOps role?',
		'How do I stand out for a junior software engineering job?',
		'What does the market look like for cybersecurity right now?'
	];

	let draft = $state('');
	let scroller: HTMLDivElement;
	let pinned = true;

	const ready = resource((signal) => api<ReadyResponse>('/health/ready', { signal }));
	const advisorDown = $derived(ready.data ? !ready.data.checks.advisor.ok : false);
	const blocked = $derived(chat.busy || chat.cooldown > 0 || advisorDown);

	// keep the newest text in view, unless the user scrolled up to read
	$effect(() => {
		void chat.messages.at(-1)?.text;
		void chat.messages.length;
		if (pinned) tick().then(() => scroller?.scrollTo({ top: scroller.scrollHeight }));
	});
	const onScroll = () => (pinned = scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight < 80);

	function submit(text = draft) {
		if (!text.trim() || blocked) return;
		draft = '';
		pinned = true;
		void chat.send(text);
	}
	const host = (u?: string) => { try { return new URL(u ?? '').hostname; } catch { return ''; } };
	const safeUrl = (u?: unknown) => (typeof u === 'string' && /^https?:\/\//i.test(u) ? u : undefined);
</script>

<svelte:head><title>Advisor · Industry Readiness</title></svelte:head>

<div class="page chat-page">
	<div class="page-head" style="margin-bottom:var(--space-3)">
		<div><h1>Career advisor</h1><p>Answers are grounded in current job-market data</p></div>
		<button class="btn" onclick={() => chat.newChat()} disabled={chat.messages.length === 0}>
			<SquarePen size={16} aria-hidden="true" /> New chat
		</button>
	</div>

	{#if advisorDown}
		<div class="alert alert-warn" role="status" style="margin-bottom:var(--space-3)">The advisor is temporarily unavailable. You can still use the dashboard and job board.</div>
	{/if}

	<div class="card chat" style="padding:0">
		<div class="scroll" bind:this={scroller} onscroll={onScroll} aria-live="polite" aria-label="Conversation">
			{#if chat.messages.length === 0}
				<div class="empty">
					<Sparkles size={32} aria-hidden="true" />
					<h3>Ask about skills, roles or the market</h3>
					<div class="stack-sm" style="max-width:480px;margin:var(--space-4) auto 0">
						{#each PROMPTS as p (p)}
							<button class="btn" disabled={blocked} onclick={() => submit(p)}>{p}</button>
						{/each}
					</div>
				</div>
			{/if}

			{#each chat.messages as m (m.id)}
				{#if m.role === 'user'}
					<div class="bubble user">{m.text}</div>
				{:else}
					<div class="bubble bot">
						{#if m.corrected}<div class="hint" style="margin-bottom:6px">Interpreted as: “{m.corrected}”</div>{/if}
						{#if m.text}
							<div class="md">{@html renderMarkdown(m.text)}</div>
						{:else if m.streaming}
							<span class="muted">{m.status ?? 'Thinking…'}</span>
						{/if}
						{#if m.streaming && m.text && m.status}<div class="hint">{m.status}</div>{/if}

						{#each m.notes as n (n)}<div class="alert alert-warn small" style="margin-top:8px">{n}</div>{/each}

						{#if m.error}
							<div class="alert alert-error small" role="alert" style="margin-top:8px">
								{m.error.message}
								{#if m.error.retryable && !chat.busy}
									<button class="btn btn-sm" style="margin-left:8px" onclick={() => chat.retry()}><RotateCcw size={14} aria-hidden="true" /> Try again</button>
								{/if}
							</div>
						{/if}

						{#if m.sources.length}
							<div class="sources">
								<span class="hint">Sources</span>
								{#each m.sources as s, i (i)}
									{@const url = safeUrl(s.url)}
									{#if url}
										<a class="badge" href={url} target="_blank" rel="noopener noreferrer"><LinkIcon size={11} aria-hidden="true" /> {s.title ?? host(url)}</a>
									{:else}
										<span class="badge">{s.title ?? 'Source'}</span>
									{/if}
								{/each}
							</div>
						{/if}
					</div>
				{/if}
			{/each}
		</div>

		<form class="composer" onsubmit={(e) => { e.preventDefault(); submit(); }}>
			<textarea
				class="input" rows="2" maxlength={MAX} bind:value={draft}
				placeholder={chat.cooldown > 0 ? `Too many requests. Try again in ${chat.cooldown}s` : 'Ask the advisor… (Enter to send, Shift+Enter for a new line)'}
				aria-label="Your question"
				disabled={chat.cooldown > 0 || advisorDown}
				onkeydown={(e) => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); submit(); } }}
			></textarea>
			{#if chat.busy}
				<button type="button" class="btn" onclick={() => chat.stop()} aria-label="Stop generating"><Square size={16} aria-hidden="true" /> Stop</button>
			{:else}
				<button class="btn btn-primary btn-icon" disabled={!draft.trim() || blocked} aria-label="Send"><ArrowUp size={18} aria-hidden="true" /></button>
			{/if}
		</form>
	</div>
	<p class="hint" style="margin-top:6px">The advisor can make mistakes. Check important details against the original postings.</p>
</div>

<style>
	.chat-page { display: flex; flex-direction: column; height: calc(100vh - 56px); }
	.chat { flex: 1; min-height: 0; display: flex; flex-direction: column; }
	.scroll { flex: 1; overflow-y: auto; padding: var(--space-5); display: flex; flex-direction: column; gap: var(--space-4); }
	.bubble { max-width: 78%; padding: 10px 14px; border-radius: 12px; overflow-wrap: anywhere; }
	.user { align-self: flex-end; background: var(--color-primary); color: var(--color-on-primary); white-space: pre-wrap; }
	.bot { align-self: flex-start; background: var(--color-muted); }
	.sources { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin-top: 10px; }
	.sources a.badge { background: var(--color-card); text-decoration: none; color: var(--color-primary); }
	.composer { display: flex; gap: var(--space-2); align-items: flex-end; padding: var(--space-3) var(--space-4); border-top: 1px solid var(--color-border); }
	.composer textarea { resize: none; }
	.md :global(p) { margin: 0 0 0.6em; }
	.md :global(p:last-child) { margin-bottom: 0; }
	.md :global(ul), .md :global(ol) { margin: 0.4em 0; padding-left: 1.3em; }
	.md :global(code) { background: var(--color-card); padding: 1px 5px; border-radius: 4px; }
	.md :global(pre) { background: var(--color-card); padding: 10px; border-radius: 8px; overflow-x: auto; }
	.md :global(pre code) { padding: 0; }
</style>
