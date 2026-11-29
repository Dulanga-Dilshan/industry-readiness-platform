<script lang="ts">
	import { untrack } from 'svelte';
	import { auth } from '$lib/auth.svelte';
	import { CATEGORIES, community, type Category, type Sort } from '$lib/community';
	import { hasSamples, loadSamples, removeSamples } from '$lib/community/local';
	import { timeAgo } from '$lib/format';
	import { resource } from '$lib/resource.svelte';
	import NewTopicModal from '$lib/components/NewTopicModal.svelte';
	import { Search, Plus, MessageCircle, Clock, Flame, CircleHelp, LayoutGrid, Info } from '@lucide/svelte';

	const PAGE = 10;
	const SORTS: { value: Sort; label: string; icon: typeof Clock }[] = [
		{ value: 'latest', label: 'Latest', icon: Clock },
		{ value: 'popular', label: 'Popular', icon: Flame },
		{ value: 'unanswered', label: 'Unanswered', icon: CircleHelp }
	];

	let category = $state<Category | ''>('');
	let sort = $state<Sort>('latest');
	let qInput = $state('');
	let search = $state('');
	let limit = $state(PAGE);
	let creating = $state(false);
	let samples = $state(hasSamples());
	let version = $state(0); // bump to refetch after sample changes

	let timer: ReturnType<typeof setTimeout>;
	function onSearch() { clearTimeout(timer); timer = setTimeout(() => { search = qInput.trim(); limit = PAGE; }, 250); }
	const pick = (fn: () => void) => { fn(); limit = PAGE; };

	const topics = resource((signal) => { void version; return community.listTopics({ category, search, sort, limit, offset: 0 }); });
	const total = $derived(topics.data?.total ?? 0);

	function toggleSamples() {
		if (samples) removeSamples(); else loadSamples();
		samples = hasSamples();
		version++;
	}
	const initial = (a: string) => (a[0] ?? '?').toUpperCase();
</script>

<svelte:head><title>Community · Industry Readiness</title></svelte:head>

<div class="page wide">
	<div class="page-head">
		<div>
			<h1>Community</h1>
			<p>Ask questions, share knowledge and discuss technologies and career paths.</p>
		</div>
		<button class="btn btn-primary" onclick={() => (creating = true)}><Plus size={18} aria-hidden="true" /> Create discussion</button>
	</div>

	{#if community.mode === 'local'}
		<div class="preview" role="note">
			<Info size={16} aria-hidden="true" />
			<span><strong>Preview mode.</strong> The Community service isn't connected yet, so discussions are saved in this browser only.</span>
			<button class="btn btn-sm" onclick={toggleSamples}>{samples ? 'Remove sample discussions' : 'Load sample discussions'}</button>
		</div>
	{/if}

	<div class="layout">
		<nav class="rail" aria-label="Categories">
			<h2>Categories</h2>
			<button class="cat" aria-current={category === '' ? 'true' : undefined} onclick={() => pick(() => (category = ''))}><LayoutGrid size={16} aria-hidden="true" /> All discussions</button>
			{#each CATEGORIES as c (c)}
				<button class="cat" aria-current={category === c ? 'true' : undefined} onclick={() => pick(() => (category = c))}>{c}</button>
			{/each}
		</nav>

		<section class="feed" aria-label="Discussions">
			<div class="toolbar">
				<div class="search">
					<Search size={16} aria-hidden="true" />
					<input class="input" type="search" placeholder="Search discussions" aria-label="Search discussions" bind:value={qInput} oninput={onSearch} />
				</div>
				<div class="segmented" role="group" aria-label="Sort">
					{#each SORTS as s (s.value)}
						<button aria-pressed={sort === s.value} onclick={() => pick(() => (sort = s.value))}>{s.label}</button>
					{/each}
				</div>
			</div>

			{#if topics.error && !topics.data}
				<div class="alert alert-error row" role="alert"><span>{topics.error.message}</span><span class="spacer"></span><button class="btn btn-sm" onclick={() => topics.reload()}>Retry</button></div>
			{:else if !topics.data}
				<div class="stack-sm" aria-busy="true">{#each [0, 1, 2, 3] as i (i)}<div class="skeleton" style="height:92px;border-radius:14px"></div>{/each}</div>
			{:else if topics.data.items.length === 0}
				<div class="card empty">
					<MessageCircle size={30} aria-hidden="true" />
					<h3>{search || category || sort === 'unanswered' ? 'No discussions match' : 'No discussions yet'}</h3>
					<p>{search || category ? 'Try another search or category.' : 'Be the first to start one.'}</p>
					<button class="btn btn-primary" style="margin-top:12px" onclick={() => (creating = true)}><Plus size={16} aria-hidden="true" /> Create discussion</button>
				</div>
			{:else}
				<ul class="topics" style:opacity={topics.loading ? 0.6 : 1}>
					{#each topics.data.items as t (t.id)}
						<li>
							<a class="topic" href="/community/{t.id}">
								<span class="avatar" aria-hidden="true">{initial(t.author)}</span>
								<span class="main">
									<span class="line1"><span class="badge cat-badge">{t.category}</span>{#if t.sample}<span class="badge">Sample</span>{/if}</span>
									<span class="title">{t.title}</span>
									<span class="meta">by {t.author} · {timeAgo(t.createdAt)}{#if t.replyCount > 0} · active {timeAgo(t.lastActivityAt)}{/if}</span>
								</span>
								<span class="replies" class:zero={t.replyCount === 0} aria-label="{t.replyCount} replies"><MessageCircle size={16} aria-hidden="true" /> {t.replyCount}</span>
							</a>
						</li>
					{/each}
				</ul>
				{#if topics.data.items.length < total}
					<div style="text-align:center;margin-top:var(--space-4)"><button class="btn" onclick={() => (limit += PAGE)}>Load more</button></div>
				{/if}
			{/if}
		</section>
	</div>
</div>

<NewTopicModal bind:open={creating} defaultCategory={category} />

<style>
	.page.wide { max-width: 1100px; }
	.preview { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; padding: 10px 14px; margin-bottom: var(--space-5); border: 1px dashed var(--color-brand-soft); border-radius: 12px; background: var(--color-brand-tint); font-size: 0.9375rem; }
	.preview span { flex: 1; min-width: 220px; }
	.layout { display: grid; grid-template-columns: 220px minmax(0, 1fr); gap: var(--space-5); align-items: start; }
	.rail { position: sticky; top: calc(var(--nav-h) + 20px); display: flex; flex-direction: column; gap: 2px; }
	.rail h2 { font-size: 0.75rem; text-transform: uppercase; letter-spacing: 0.06em; color: var(--color-muted-foreground); padding: 0 12px 8px; }
	.cat { display: flex; align-items: center; gap: 8px; width: 100%; min-height: 38px; padding: 0 12px; border: 0; border-radius: 8px; background: transparent; font: inherit; font-size: 0.9375rem; color: var(--color-foreground); text-align: left; cursor: pointer; transition: background-color 0.15s ease; }
	.cat:hover { background: var(--color-muted); }
	.cat[aria-current='true'] { background: var(--color-brand-tint); color: var(--color-primary); font-weight: 600; }

	.toolbar { display: flex; flex-wrap: wrap; gap: var(--space-3); align-items: center; margin-bottom: var(--space-4); }
	.search { position: relative; flex: 1; min-width: 220px; }
	.search :global(svg) { position: absolute; left: 12px; top: 12px; color: var(--color-muted-foreground); }
	.search .input { padding-left: 36px; }

	.topics { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-3); transition: opacity 0.15s ease; }
	.topic { display: flex; align-items: center; gap: 14px; padding: 16px 18px; background: var(--color-card); border: 1px solid var(--color-border); border-radius: 14px; text-decoration: none; color: inherit; box-shadow: var(--shadow-card); transition: border-color 0.15s ease; }
	.topic:hover { border-color: var(--color-primary); }
	.avatar { flex: none; width: 38px; height: 38px; border-radius: 50%; display: grid; place-items: center; background: var(--color-brand-tint); color: var(--color-primary); font-weight: 600; }
	.main { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 4px; }
	.line1 { display: flex; gap: 6px; }
	.cat-badge { background: var(--color-brand-tint); color: var(--color-primary); }
	.title { font-weight: 600; font-size: 1.0625rem; line-height: 1.35; overflow-wrap: anywhere; }
	.meta { font-size: 0.8125rem; color: var(--color-muted-foreground); }
	.replies { flex: none; display: inline-flex; align-items: center; gap: 6px; padding: 6px 12px; border-radius: 999px; background: var(--color-muted); font-weight: 600; font-size: 0.875rem; }
	.replies.zero { color: var(--color-muted-foreground); font-weight: 500; }

	@media (max-width: 860px) { .layout { grid-template-columns: 1fr; } .rail { position: static; flex-direction: row; flex-wrap: wrap; } .rail h2 { width: 100%; } .cat { width: auto; border: 1px solid var(--color-border); } }
</style>
