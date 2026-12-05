<script lang="ts">
	import { onMount, tick, untrack } from 'svelte';
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { api } from '$lib/api';
	import { auth } from '$lib/auth.svelte';
	import { chat } from '$lib/chat.svelte';
	import { renderMarkdown } from '$lib/markdown';
	import { resource } from '$lib/resource.svelte';
	import { hostOf } from '$lib/sources';
	import type { ReadyResponse } from '$lib/types';
	import AdvisorHistory from '$lib/components/AdvisorHistory.svelte';
	import Logo from '$lib/components/Logo.svelte';
	import { ArrowUp, Square, RotateCcw, Copy, Check, ExternalLink, ArrowDown, TriangleAlert, PanelLeftOpen, Wrench } from '@lucide/svelte';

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
	let historyOpen = $state(true);
	onMount(() => {
		try { historyOpen = localStorage.getItem('advisor-history') !== 'closed'; } catch { /* ignore */ }
		if (matchMedia('(max-width: 900px)').matches) historyOpen = false;
	});
	function setHistory(v: boolean) {
		historyOpen = v;
		try { localStorage.setItem('advisor-history', v ? 'open' : 'closed'); } catch { /* ignore */ }
	}

	// The URL decides which conversation is open (/advisor or /advisor?c=<id>)
	$effect(() => {
		const id = page.url.searchParams.get('c');
		const userId = auth.user?.id;
		untrack(() => {
			if (userId) chat.load(userId);
			chat.open(userId ? id : null);
		});
	});

	const ready = resource((signal) => api<ReadyResponse>('/health/ready', { signal }));
	const advisorDown = $derived(ready.data ? !ready.data.checks.advisor.ok : false);
	const blocked = $derived(chat.busy || chat.cooldown > 0 || advisorDown);
	const empty = $derived(chat.messages.length === 0);
	const lastIdx = $derived(chat.messages.length - 1);
	const reportOnly = $derived(chat.messages.length === 1 && !!chat.messages[0]?.comparison);

	// keep the newest text in view unless the user scrolled up to read
	$effect(() => {
		void chat.messages.at(-1)?.text;
		void chat.messages.length;
		void chat.activeId;
		if (pinned && !reportOnly) tick().then(() => scroller?.scrollTo({ top: scroller.scrollHeight }));
	});
	$effect(() => {
		const startAtTop = reportOnly;
		if (chat.activeId) { pinned = true; tick().then(() => scroller?.scrollTo({ top: startAtTop ? 0 : scroller.scrollHeight })); }
	});
	const onScroll = () => { if (scroller) pinned = scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight < 80; };

	function resize() {
		if (!ta) return;
		ta.style.height = 'auto';
		ta.style.height = Math.min(ta.scrollHeight, 220) + 'px';
	}

	async function draftFollowUp(question: string) {
		draft = question.slice(0, MAX);
		await tick();
		resize();
		ta?.focus();
	}

	async function submit(text = draft) {
		const q = text.trim();
		if (!q) return;
		if (!auth.user) {
			await goto('/login?next=%2Fadvisor');
			return;
		}
		if (blocked) return;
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

{#snippet guideItem(item: string)}
	{@const exampleStart = item.indexOf('Example:')}
	<li>
		{#if exampleStart < 0}
			{item}
		{:else}
			{item.slice(0, exampleStart).trim()}
			<p class="guide-example"><strong>Example</strong> {item.slice(exampleStart + 'Example:'.length).trim()}</p>
		{/if}
	</li>
{/snippet}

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
			disabled={!!auth.user && (chat.cooldown > 0 || advisorDown)}
			onkeydown={(e) => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); submit(); } }}
		></textarea>
		<div class="composer-bar">
			<span class="hint count" class:near={draft.length > MAX - 200}>{draft.length > MAX - 300 ? `${draft.length}/${MAX}` : ''}</span>
			{#if chat.busy}
				<button type="button" class="send stop" onclick={() => chat.stop()} aria-label="Stop generating" title="Stop"><Square size={14} fill="currentColor" aria-hidden="true" /></button>
			{:else}
				<button class="send" disabled={!draft.trim() || (!!auth.user && blocked)} aria-label="Send message" title="Send"><ArrowUp size={18} aria-hidden="true" /></button>
			{/if}
		</div>
	</form>
{/snippet}

<div class="shell">
	{#if auth.user && historyOpen}<AdvisorHistory onclose={() => setHistory(false)} />{/if}

	<section class="advisor">
		<header class="adv-head">
			{#if auth.user && !historyOpen}
				<button class="icon-btn" onclick={() => setHistory(true)} aria-label="Show chat history" title="Show chat history"><PanelLeftOpen size={18} aria-hidden="true" /></button>
			{/if}
			<h1 class="title">{empty ? 'New chat' : chat.active?.title}</h1>
		</header>

		{#if advisorDown}
			<div class="banner" role="status"><TriangleAlert size={16} aria-hidden="true" /> The advisor is temporarily unavailable. You can still browse jobs and the community.</div>
		{/if}

		{#if empty}
			<div class="hero">
				<div class="welcome">
					<Logo size={56} />
					<h2>How can I help with your career?</h2>
				</div>
				<div class="chips" role="group" aria-label="Suggested questions">
					{#each PROMPTS as p (p)}
						<button class="chip" disabled={!!auth.user && blocked} onclick={() => submit(p)}>{p}</button>
					{/each}
				</div>
				<div class="column">{@render composer()}</div>
			</div>
		{:else}
			<div class="scroll" bind:this={scroller} onscroll={onScroll}>
				<div class="column thread" role="log" aria-live="polite" aria-label="Conversation">
					{#each chat.messages as m, i (m.id)}
						{#if m.role === 'user'}
							<div class="msg user"><div class="bubble">{m.text}</div></div>
						{:else}
							<div class="msg bot">
								<div class="who"><Logo size={26} /><span>Career Advisor</span></div>
								<div class="bot-body">
									{#if m.comparison}
										{@const guide = m.comparison}
										{@const result = guide.result}
										<section class="card cv-guide stack">
											<header class="guide-head">
												<div><h2>CV comparison guide</h2><p>{guide.jobTitle} · {guide.company}</p></div>
												<div class="guide-score"><strong>{result.overall_score}<span>/100</span></strong><span>{result.skill_coverage ? 'Skill coverage' : 'Overall match'}</span></div>
											</header>
											<p class="hint">{result.skill_coverage
												? 'This score counts skill mentions in your CV. Review the posting for qualifications, experience, and proficiency requirements.'
												: 'This score reflects the evidence in your CV against this posting. Use it to plan improvements.'}</p>
											<section class="guide-section">
												<h3>{result.skill_coverage ? 'Skills to check in your CV' : 'Requirements to address'}</h3>
												{#if result.missing.length}
													<ul>{#each result.missing as item}<li>{item}</li>{/each}</ul>
												{:else}
													<p>{result.skill_coverage ? 'Your CV mentions all the skills checked. Strengthen the most relevant examples before applying.' : 'The comparison found no clear gaps. Review the original posting before applying.'}</p>
												{/if}
											</section>
											<section class="guide-section">
												<h3>How to improve your CV</h3>
												<ul>
													{#each result.changes as item}
														{@render guideItem(item)}
													{:else}
														{@render guideItem('Make your strongest relevant experience easier to find. Example: “Built [feature] to solve [problem] and verified it with [test or result].”')}
													{/each}
												</ul>
											</section>
											<section class="guide-section">
												<h3>Your next steps</h3>
												<ol>{#each result.suggestions as item}{@render guideItem(item)}{/each}</ol>
											</section>
											<div class="row wrap" role="group" aria-label="Suggested follow-up questions">
												<button type="button" class="btn btn-sm" onclick={() => draftFollowUp(`Suggest a practical learning project for someone preparing for a ${guide.jobTitle} role.`)}>Plan a practice project</button>
												<button type="button" class="btn btn-sm" onclick={() => draftFollowUp(`Help me prepare for an interview for a ${guide.jobTitle} role.`)}>Prepare for an interview</button>
											</div>
										</section>
									{/if}
									{#if m.corrected}<div class="hint" style="margin-bottom:6px">Interpreted as: “{m.corrected}”</div>{/if}

									{#if m.tools?.length || (m.usedTools && !m.tools?.length)}
										<div class="tools">
											<Wrench size={13} aria-hidden="true" />
											{#if m.tools?.length}{#each m.tools as t (t)}<span class="tool">{t}</span>{/each}{:else}<span class="tool">Used a tool</span>{/if}
										</div>
									{/if}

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
</div>

<style>
	.shell { display: flex; height: calc(100dvh - var(--nav-h)); background: var(--color-background); }
	.advisor { flex: 1; min-width: 0; height: 100%; display: flex; flex-direction: column; }
	.adv-head { flex: none; height: 52px; display: flex; align-items: center; gap: 8px; padding: 0 var(--space-5); }
	.icon-btn { display: inline-flex; align-items: center; justify-content: center; width: 34px; height: 34px; border-radius: 8px; border: 1px solid var(--color-border); background: var(--color-card); color: var(--color-muted-foreground); cursor: pointer; }
	.icon-btn:hover { color: var(--color-foreground); background: var(--color-muted); }
	.title { font-size: 0.9375rem; font-weight: 500; color: var(--color-muted-foreground); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }

	.banner { display: flex; align-items: center; gap: 8px; margin: 0 auto var(--space-3); max-width: 760px; width: calc(100% - 48px); padding: 10px 14px; border-radius: 10px; background: var(--color-warning-bg); color: var(--color-warning-fg); font-size: 0.9375rem; }
	.column { width: 100%; max-width: 760px; margin: 0 auto; padding: 0 var(--space-5); }

	/* ---- empty state: welcome sits above the vertical midpoint; prompts centred above the composer */
	.hero { flex: 1; min-height: 0; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: var(--space-5); padding-bottom: 18vh; overflow-y: auto; }
	.welcome { display: flex; flex-direction: column; align-items: center; gap: var(--space-4); }
	.welcome h2 { font-size: clamp(1.5rem, 3vw, 2rem); font-weight: 600; letter-spacing: -0.01em; text-align: center; padding: 0 var(--space-5); }
	.chips { display: flex; flex-wrap: wrap; justify-content: center; gap: 10px; max-width: 760px; padding: 0 var(--space-5); }
	.chip { padding: 9px 16px; border: 1px solid var(--color-border); border-radius: 999px; background: var(--color-card); color: var(--color-foreground); font: inherit; font-size: 0.9375rem; cursor: pointer; transition: background-color 0.15s ease, border-color 0.15s ease; }
	.chip:hover:not(:disabled) { background: var(--color-brand-tint); border-color: var(--color-primary); }
	.chip:disabled { opacity: 0.5; cursor: not-allowed; }

	/* ---- thread */
	.scroll { flex: 1; min-height: 0; overflow-y: auto; }
	.thread { display: flex; flex-direction: column; gap: var(--space-5); padding-top: var(--space-4); padding-bottom: var(--space-5); }
	.msg.user { display: flex; justify-content: flex-end; }
	.bubble { max-width: 85%; padding: 10px 16px; border-radius: 18px; background: var(--color-bubble); white-space: pre-wrap; overflow-wrap: anywhere; line-height: 1.55; }
	.msg.bot { display: flex; flex-direction: column; gap: 8px; }
	.who { display: flex; align-items: center; gap: 8px; font-size: 0.875rem; font-weight: 600; }
	.bot-body { padding-left: 34px; line-height: 1.7; overflow-wrap: anywhere; }
	.cv-guide { padding: var(--space-4); }
	.guide-head { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-start; gap: var(--space-3); }
	.guide-head h2 { font-size: 1.25rem; }
	.guide-head p { margin-top: var(--space-1); color: var(--color-muted-foreground); }
	.guide-score { display: grid; gap: 2px; padding: var(--space-2) var(--space-3); border-radius: 8px; background: var(--color-brand-tint); color: var(--color-primary); font-size: 0.8125rem; }
	.guide-score strong { font-size: 1.3rem; line-height: 1.2; }
	.guide-score strong span { font-size: 0.875rem; }
	.guide-section { padding-top: var(--space-3); border-top: 1px solid var(--color-border); }
	.guide-section ul, .guide-section ol { margin: var(--space-1) 0 0; padding-left: var(--space-5); }
	.guide-section li + li { margin-top: var(--space-1); }
	.guide-example { margin-top: var(--space-1); padding: var(--space-2) var(--space-3); border-radius: 8px; background: var(--color-muted); font-size: 0.875rem; }
	.guide-example strong { margin-right: 4px; }
	@media (max-width: 560px) { .bot-body:has(.cv-guide) { padding-left: 0; } }
	.tools { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin-bottom: 8px; color: var(--color-muted-foreground); }
	.tool { padding: 2px 10px; border-radius: 999px; background: var(--color-brand-tint); color: var(--color-primary); font-size: 0.8125rem; font-weight: 500; }

	.thinking { display: flex; align-items: center; gap: 10px; color: var(--color-muted-foreground); font-size: 0.9375rem; margin-top: 4px; }
	.dots { display: inline-flex; gap: 4px; }
	.dots i { width: 6px; height: 6px; border-radius: 50%; background: var(--color-primary); animation: bounce 1.2s infinite ease-in-out; }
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
	a.src:hover { border-color: var(--color-primary); background: var(--color-brand-tint); }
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
	.composer:focus-within { border-color: var(--color-primary); }
	.composer textarea { width: 100%; min-height: 28px; max-height: 220px; padding: 0; border: 0; outline: 0; resize: none; background: transparent; color: var(--color-foreground); font: inherit; font-size: 1rem; line-height: 1.6; }
	.composer textarea::placeholder { color: var(--color-muted-foreground); }
	.composer-bar { display: flex; align-items: center; justify-content: space-between; min-height: 36px; }
	.count { font-size: 0.75rem; }
	.count.near { color: var(--color-destructive); }
	.send { width: 36px; height: 36px; display: grid; place-items: center; border: 0; border-radius: 50%; background: var(--color-primary); color: var(--color-on-primary); cursor: pointer; transition: background-color 0.15s ease, opacity 0.15s ease; }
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

	@media (max-width: 900px) { .shell > :global(.history) { position: fixed; z-index: 40; top: var(--nav-h); bottom: 0; left: 0; box-shadow: 0 0 40px rgb(0 0 0 / 0.2); } }
</style>
