<script lang="ts">
	import { tick, untrack } from 'svelte';
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { api } from '$lib/api';
	import { chat } from '$lib/chat.svelte';
	import { renderMarkdown } from '$lib/markdown';
	import { resource } from '$lib/resource.svelte';
	import { hostOf } from '$lib/sources';
	import type { ReadyResponse } from '$lib/types';
	import { ArrowUp, Square, RotateCcw, Sparkles, Copy, Check, ExternalLink, ArrowDown, TriangleAlert } from '@lucide/svelte';

	const MAX = 2000;
	const PROMPTS = [
		'Which skills should I learn first for a DevOps role?',
		'How do I stand out for a junior software engineering job?',
		'What does the market look like for cybersecurity right now?'
	];

	let draft = $state('');
	let ta = $state<HTMLTextAreaElement>();
	let scroller = $state<HTMLDivElement>();
	let pinned = $state(true);
	let copiedId = $state('');

	// The URL decides which conversation is open (/advisor or /advisor?c=<id>)
	$effect(() => {
		const id = page.url.searchParams.get('c');
		untrack(() => chat.open(id));
	});

	const ready = resource((signal) => api<ReadyResponse>('/health/ready', { signal }));
	const advisorDown = $derived(ready.data ? !ready.data.checks.advisor.ok : false);
	const blocked = $derived(chat.busy || chat.cooldown > 0 || advisorDown);
	const empty = $derived(chat.messages.length === 0);
	const lastIdx = $derived(chat.messages.length - 1);

	// keep the newest text in view unless the user scrolled up to read
	$effect(() => {
		void chat.messages.at(-1)?.text;
		void chat.messages.length;
		void chat.activeId;
		if (pinned) tick().then(() => scroller?.scrollTo({ top: scroller.scrollHeight }));
	});
	$effect(() => {
		if (chat.activeId) { pinned = true; tick().then(() => scroller?.scrollTo({ top: scroller.scrollHeight })); }
	});
	const onScroll = () => { if (scroller) pinned = scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight < 80; };

	function resize() {
		if (!ta) return;
		ta.style.height = 'auto';
		ta.style.height = Math.min(ta.scrollHeight, 220) + 'px';
	}

	async function submit(text = draft) {
		const q = text.trim();
		if (!q || blocked) return;
		draft = '';
		pinned = true;
		const id = chat.ensureConversation();
		if (page.url.searchParams.get('c') !== id) {
			await goto(`/advisor?c=${id}`, { replaceState: true, keepFocus: true, noScroll: true });
		}
		void chat.send(q);
		await tick();
		resize();
		ta?.focus();
	}

	async function copy(id: string, text: string) {
		try {
			await navigator.clipboard.writeText(text);
			copiedId = id;
			setTimeout(() => (copiedId = ''), 1500);
		} catch { /* clipboard unavailable */ }
	}
</script>

<svelte:head><title>{chat.active?.title && !empty ? `${chat.active.title} · ` : ''}Advisor · Industry Readiness</title></svelte:head>

{#snippet composer()}
	<form class="composer" onsubmit={(e) => { e.preventDefault(); submit(); }}>
		<textarea
			bind:this={ta}
			bind:value={draft}
			oninput={resize}
			rows="1"
			maxlength={MAX}
			aria-label="Your question"
			placeholder={chat.cooldown > 0 ? `Too many requests. Try again in ${chat.cooldown}s` : 'Ask about skills, roles or the job market'}
			disabled={chat.cooldown > 0 || advisorDown}
			onkeydown={(e) => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); submit(); } }}
		></textarea>
		<div class="composer-bar">
			<span class="hint count" class:near={draft.length > MAX - 200}>{draft.length > MAX - 300 ? `${draft.length}/${MAX}` : ''}</span>
			{#if chat.busy}
				<button type="button" class="send stop" onclick={() => chat.stop()} aria-label="Stop generating" title="Stop"><Square size={14} fill="currentColor" aria-hidden="true" /></button>
			{:else}
				<button class="send" disabled={!draft.trim() || blocked} aria-label="Send message" title="Send"><ArrowUp size={18} aria-hidden="true" /></button>
			{/if}
		</div>
	</form>
{/snippet}

<section class="advisor">
	<header class="adv-head">
		<h1 class="title">{empty ? 'New chat' : chat.active?.title}</h1>
	</header>

	{#if advisorDown}
		<div class="banner" role="status"><TriangleAlert size={16} aria-hidden="true" /> The advisor is temporarily unavailable. You can still use the dashboard and job board.</div>
	{/if}

	{#if empty}
		<div class="hero">
			<div class="mark"><Sparkles size={30} aria-hidden="true" /></div>
			<h2>How can I help with your career?</h2>
			<div class="column">{@render composer()}</div>
			<div class="chips">
				{#each PROMPTS as p (p)}
					<button class="chip" disabled={blocked} onclick={() => submit(p)}>{p}</button>
				{/each}
			</div>
		</div>
	{:else}
		<div class="scroll" bind:this={scroller} onscroll={onScroll}>
			<div class="column thread" role="log" aria-live="polite" aria-label="Conversation">
				{#each chat.messages as m, i (m.id)}
					{#if m.role === 'user'}
						<div class="msg user"><div class="bubble">{m.text}</div></div>
					{:else}
						<div class="msg bot">
							{#if m.corrected}<div class="hint" style="margin-bottom:6px">Interpreted as: “{m.corrected}”</div>{/if}

							{#if m.text}
								<div class="md">{@html renderMarkdown(m.text)}</div>
							{/if}
							{#if m.streaming}
								<div class="thinking" role="status"><span class="dots" aria-hidden="true"><i></i><i></i><i></i></span> {m.status ?? (m.text ? '' : 'Thinking')}</div>
							{/if}

							{#each m.notes as n (n)}<div class="note">{n}</div>{/each}

							{#if m.error}
								<div class="error" role="alert">
									<span>{m.error.message}</span>
									{#if m.error.retryable && !chat.busy && i === lastIdx}
										<button class="btn btn-sm" onclick={() => chat.retry()}><RotateCcw size={14} aria-hidden="true" /> Try again</button>
									{/if}
								</div>
							{/if}

							{#if m.sources.length}
								<div class="sources">
									<span class="src-label">Sources</span>
									<ul>
										{#each m.sources as s, n (n)}
											<li>
												{#if s.url}
													<a class="src" href={s.url} target="_blank" rel="noopener noreferrer" title={s.url}>
														<span class="num">{n + 1}</span>
														<span class="src-text"><span class="src-title">{s.title}</span><span class="src-host">{hostOf(s.url)}</span></span>
														<ExternalLink size={13} aria-label="opens in a new tab" />
													</a>
												{:else}
													<span class="src plain"><span class="num">{n + 1}</span><span class="src-text"><span class="src-title">{s.title}</span></span></span>
												{/if}
											</li>
										{/each}
									</ul>
								</div>
							{/if}

							{#if !m.streaming && m.text}
								<div class="actions">
									<button class="act" onclick={() => copy(m.id, m.text)} aria-label="Copy answer">
										{#if copiedId === m.id}<Check size={15} aria-hidden="true" /> Copied{:else}<Copy size={15} aria-hidden="true" /> Copy{/if}
									</button>
									{#if i === lastIdx && !chat.busy}
										<button class="act" onclick={() => chat.retry()} aria-label="Regenerate answer"><RotateCcw size={15} aria-hidden="true" /> Retry</button>
									{/if}
								</div>
							{/if}
						</div>
					{/if}
				{/each}
			</div>
		</div>

		<div class="dock">
			{#if !pinned}
				<button class="to-bottom" onclick={() => scroller?.scrollTo({ top: scroller.scrollHeight, behavior: 'smooth' })} aria-label="Scroll to latest message"><ArrowDown size={16} aria-hidden="true" /></button>
			{/if}
			<div class="column">
				{@render composer()}
				<p class="foot">The advisor can make mistakes. Check important details against the original postings.</p>
			</div>
		</div>
	{/if}
</section>

<style>
	.advisor { height: 100dvh; display: flex; flex-direction: column; }
	.adv-head { flex: none; height: 56px; display: flex; align-items: center; padding: 0 var(--space-5); }
	:global(.shell.collapsed) .adv-head { padding-left: 64px; }
	.title { font-size: 0.9375rem; font-weight: 500; color: var(--color-muted-foreground); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }

	.banner { display: flex; align-items: center; gap: 8px; margin: 0 auto var(--space-3); max-width: 760px; width: calc(100% - 48px); padding: 10px 14px; border-radius: 10px; background: var(--color-warning-bg); color: var(--color-warning-fg); font-size: 0.9375rem; }

	.column { width: 100%; max-width: 760px; margin: 0 auto; padding: 0 var(--space-5); }

	/* ---- empty state */
	.hero { flex: 1; min-height: 0; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: var(--space-5); padding-bottom: 12vh; overflow-y: auto; }
	.mark { color: var(--color-primary); }
	.hero h2 { font-size: clamp(1.5rem, 3vw, 2rem); font-weight: 500; text-align: center; padding: 0 var(--space-5); }
	.chips { display: flex; flex-wrap: wrap; justify-content: center; gap: 8px; max-width: 760px; padding: 0 var(--space-5); }
	.chip { padding: 8px 14px; border: 1px solid var(--color-border); border-radius: 999px; background: var(--color-card); color: var(--color-foreground); font: inherit; font-size: 0.9375rem; cursor: pointer; transition: background-color 0.15s ease, border-color 0.15s ease; }
	.chip:hover:not(:disabled) { background: var(--color-muted); }
	.chip:disabled { opacity: 0.5; cursor: not-allowed; }

	/* ---- thread */
	.scroll { flex: 1; min-height: 0; overflow-y: auto; }
	.thread { display: flex; flex-direction: column; gap: var(--space-5); padding-top: var(--space-4); padding-bottom: var(--space-5); }
	.msg.user { display: flex; justify-content: flex-end; }
	.bubble { max-width: 85%; padding: 10px 16px; border-radius: 18px; background: var(--color-bubble); white-space: pre-wrap; overflow-wrap: anywhere; line-height: 1.55; }
	.msg.bot { line-height: 1.7; overflow-wrap: anywhere; }

	.thinking { display: flex; align-items: center; gap: 10px; color: var(--color-muted-foreground); font-size: 0.9375rem; margin-top: 4px; }
	.dots { display: inline-flex; gap: 4px; }
	.dots i { width: 6px; height: 6px; border-radius: 50%; background: var(--color-muted-foreground); animation: bounce 1.2s infinite ease-in-out; }
	.dots i:nth-child(2) { animation-delay: 0.15s; }
	.dots i:nth-child(3) { animation-delay: 0.3s; }
	@keyframes bounce { 0%, 80%, 100% { opacity: 0.3; transform: translateY(0); } 40% { opacity: 1; transform: translateY(-3px); } }

	.note { margin-top: 10px; padding: 10px 14px; border-radius: 10px; background: var(--color-warning-bg); color: var(--color-warning-fg); font-size: 0.9375rem; }
	.error { display: flex; align-items: center; justify-content: space-between; gap: var(--space-3); margin-top: 10px; padding: 10px 14px; border: 1px solid var(--color-destructive); border-radius: 10px; font-size: 0.9375rem; }

	/* ---- sources: every entry with a URL is a real link that opens in a new tab */
	.sources { margin-top: var(--space-4); }
	.src-label { display: block; margin-bottom: 8px; font-size: 0.8125rem; font-weight: 600; color: var(--color-muted-foreground); }
	.sources ul { list-style: none; margin: 0; padding: 0; display: flex; flex-wrap: wrap; gap: 8px; }
	.src { display: inline-flex; align-items: center; gap: 10px; max-width: 280px; padding: 8px 12px; border: 1px solid var(--color-border); border-radius: 12px; background: var(--color-card); color: var(--color-foreground); text-decoration: none; transition: border-color 0.15s ease, background-color 0.15s ease; }
	a.src:hover { border-color: var(--color-primary); background: var(--color-muted); }
	a.src:hover .src-title { color: var(--color-primary); }
	.src.plain { color: var(--color-muted-foreground); }
	.num { flex: none; width: 20px; height: 20px; display: grid; place-items: center; border-radius: 50%; background: var(--color-muted); font-size: 0.75rem; font-weight: 600; }
	.src-text { min-width: 0; display: flex; flex-direction: column; line-height: 1.3; }
	.src-title { font-size: 0.875rem; font-weight: 500; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
	.src-host { font-size: 0.75rem; color: var(--color-muted-foreground); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
	.src :global(svg:last-child) { flex: none; color: var(--color-muted-foreground); }

	.actions { display: flex; gap: 4px; margin-top: var(--space-3); }
	.act { display: inline-flex; align-items: center; gap: 6px; padding: 5px 10px; border: 0; border-radius: 8px; background: transparent; color: var(--color-muted-foreground); font: inherit; font-size: 0.8125rem; cursor: pointer; transition: background-color 0.15s ease, color 0.15s ease; }
	.act:hover { background: var(--color-muted); color: var(--color-foreground); }

	/* ---- composer */
	.dock { flex: none; position: relative; padding-bottom: var(--space-3); background: linear-gradient(to top, var(--color-background) 70%, transparent); }
	.to-bottom { position: absolute; top: -44px; left: 50%; transform: translateX(-50%); width: 34px; height: 34px; display: grid; place-items: center; border: 1px solid var(--color-border); border-radius: 50%; background: var(--color-card); color: var(--color-foreground); box-shadow: var(--shadow-composer); cursor: pointer; }
	.composer { display: flex; flex-direction: column; gap: 4px; padding: 14px 14px 10px 18px; border: 1px solid var(--color-border); border-radius: 22px; background: var(--color-card); box-shadow: var(--shadow-composer); transition: border-color 0.15s ease; }
	.composer:focus-within { border-color: var(--color-muted-foreground); }
	.composer textarea { width: 100%; min-height: 28px; max-height: 220px; padding: 0; border: 0; outline: 0; resize: none; background: transparent; color: var(--color-foreground); font: inherit; font-size: 1rem; line-height: 1.6; }
	.composer textarea::placeholder { color: var(--color-muted-foreground); }
	.composer-bar { display: flex; align-items: center; justify-content: space-between; min-height: 36px; }
	.count { font-size: 0.75rem; }
	.count.near { color: var(--color-destructive); }
	.send { width: 34px; height: 34px; display: grid; place-items: center; border: 0; border-radius: 50%; background: var(--color-primary); color: var(--color-on-primary); cursor: pointer; transition: background-color 0.15s ease, opacity 0.15s ease; }
	.send:hover:not(:disabled) { background: var(--color-primary-hover); }
	.send:disabled { opacity: 0.35; cursor: not-allowed; }
	.send.stop { background: var(--color-foreground); color: var(--color-background); }
	.foot { margin-top: 8px; text-align: center; font-size: 0.75rem; color: var(--color-muted-foreground); }

	/* ---- markdown inside answers */
	.md :global(p) { margin: 0 0 0.9em; }
	.md :global(p:last-child) { margin-bottom: 0; }
	.md :global(h1), .md :global(h2), .md :global(h3) { margin: 1.2em 0 0.5em; line-height: 1.3; }
	.md :global(h1) { font-size: 1.35rem; } .md :global(h2) { font-size: 1.2rem; } .md :global(h3) { font-size: 1.05rem; }
	.md :global(ul), .md :global(ol) { margin: 0.4em 0 0.9em; padding-left: 1.5em; }
	.md :global(li) { margin: 0.25em 0; }
	.md :global(a) { color: var(--color-primary); text-underline-offset: 2px; }
	.md :global(blockquote) { margin: 0.9em 0; padding-left: 14px; border-left: 3px solid var(--color-border); color: var(--color-muted-foreground); }
	.md :global(code) { background: var(--color-muted); padding: 2px 6px; border-radius: 5px; }
	.md :global(pre) { background: var(--color-muted); padding: 12px 14px; border-radius: 10px; overflow-x: auto; }
	.md :global(pre code) { padding: 0; background: transparent; }
	.md :global(table) { display: block; overflow-x: auto; margin: 0.9em 0; }
	.md :global(th), .md :global(td) { padding: 6px 10px; border: 1px solid var(--color-border); }
	.md :global(hr) { border: 0; border-top: 1px solid var(--color-border); margin: 1.2em 0; }
</style>
