<script lang="ts">
	import { onDestroy } from 'svelte';
	import { CATEGORIES, LIMITS, community, type Category, type Sort } from '$lib/community';
	import { timeAgo } from '$lib/format';
	import { resource } from '$lib/resource.svelte';
	import NewTopicModal from '$lib/components/NewTopicModal.svelte';
	import { ArrowUpRight, MessageCircle, Plus, Search } from '@lucide/svelte';

	const PAGE = 10;
	const SORTS: { value: Sort; label: string }[] = [
		{ value: 'latest', label: 'Latest' },
		{ value: 'popular', label: 'Popular' },
		{ value: 'unanswered', label: 'Unanswered' }
	];

	let category = $state<Category | ''>('');
	let sort = $state<Sort>('latest');
	let search = $state('');
	let offset = $state(0);
	let creating = $state(false);

	let timer: ReturnType<typeof setTimeout>;
	onDestroy(() => clearTimeout(timer));
	function onSearch(event: Event) {
		const value = (event.currentTarget as HTMLInputElement).value;
		clearTimeout(timer);
		timer = setTimeout(() => {
			search = value.trim();
			offset = 0;
		}, 250);
	}
	const pick = (fn: () => void) => { fn(); offset = 0; };

	const topics = resource((signal) => community.listTopics({ category, search, sort, limit: PAGE, offset }, signal));
	const total = $derived(topics.data?.total ?? 0);
	const initials = (author: string) => author.trim().split(/\s+/).slice(0, 2).map((word) => word[0]).join('').toUpperCase() || '?';
	const categoryLabel = (value: Category) => value.replace('/', ' / ');
</script>

<svelte:head><title>Community · Industry Readiness</title></svelte:head>

<div class="community-shell">
	<main class="community-page container">
		<header class="intro">
			<div>
				<p class="eyebrow">Community</p>
				<h1>Community</h1>
				<p class="intro-copy">Discuss IT career paths, technologies, projects, and the skills that help you become industry-ready.</p>
			</div>
			<button class="btn btn-primary create" onclick={() => (creating = true)}><Plus size={17} aria-hidden="true" /> Create discussion</button>
		</header>

		<div class="toolbar">
			<div class="search">
				<Search size={17} aria-hidden="true" />
				<input class="input" type="search" placeholder="Search discussions" aria-label="Search discussions" maxlength={LIMITS.search} oninput={onSearch} />
			</div>
			<div class="sort" role="group" aria-labelledby="sort-label">
				<span id="sort-label">Sort by</span>
				{#each SORTS as option (option.value)}
					<button aria-pressed={sort === option.value} onclick={() => pick(() => (sort = option.value))}>{option.label}</button>
				{/each}
			</div>
		</div>

		<div class="categories" role="group" aria-label="Categories">
			<button aria-pressed={category === ''} onclick={() => pick(() => (category = ''))}>All</button>
			{#each CATEGORIES as value (value)}
				<button aria-pressed={category === value} onclick={() => pick(() => (category = value))}>{categoryLabel(value)}</button>
			{/each}
		</div>

		<div class="layout">
			<section class="feed" aria-labelledby="discussions-title">
				<div class="card discussion-card">
					<header class="discussion-head">
						<h2 id="discussions-title">Discussions</h2>
						{#if topics.data && !topics.error}
							<span class="hint" aria-live="polite">{total.toLocaleString()} {total === 1 ? 'topic' : 'topics'}</span>
						{/if}
					</header>

					{#if topics.error}
						<div class="feed-error alert alert-error row" role="alert">
							<span>{topics.error.message}</span><span class="spacer"></span>
							<button class="btn btn-sm" onclick={() => topics.reload()}>Retry</button>
						</div>
					{:else if !topics.data}
						<div class="loading stack-sm" aria-busy="true" aria-label="Loading discussions">
							{#each [0, 1, 2, 3] as i (i)}<div class="skeleton"></div>{/each}
						</div>
					{:else if topics.data.items.length === 0}
						<div class="empty" aria-busy={topics.loading}>
							<MessageCircle size={26} aria-hidden="true" />
							<h3>{offset ? 'No discussions on this page' : search || category || sort === 'unanswered' ? 'No discussions match' : 'No discussions yet'}</h3>
							{#if !offset}
								<p>{search || category || sort === 'unanswered' ? 'Try a different search, category, or sort.' : 'Be the first to start one.'}</p>
							{/if}
						</div>
					{:else}
						<ul class="topics" aria-busy={topics.loading} style:opacity={topics.loading ? 0.6 : 1}>
							{#each topics.data.items as topic (topic.id)}
								<li>
									<a class="topic" href="/community/{topic.id}">
										<div class="topic-heading">
											<span>{topic.title}</span>
											<ArrowUpRight size={16} aria-hidden="true" />
										</div>
										<div class="metadata">
											<span class="badge category-badge">{categoryLabel(topic.category)}</span>
											<span class="author"><span class="avatar" aria-hidden="true">{initials(topic.author)}</span>{topic.author}</span>
											<span class="replies"><MessageCircle size={13} aria-hidden="true" /> {topic.replyCount} {topic.replyCount === 1 ? 'reply' : 'replies'}</span>
											<span>Active {timeAgo(topic.lastActivityAt)}</span>
										</div>
									</a>
								</li>
							{/each}
						</ul>
					{/if}
				</div>
				{#if topics.data && (offset > 0 || offset + PAGE < total)}
					<nav class="pagination" aria-label="Discussion pages">
						<button class="btn" disabled={topics.loading || offset === 0} onclick={() => (offset -= PAGE)}>Previous</button>
						<button class="btn" disabled={topics.loading || !!topics.error || offset + PAGE >= total || offset + PAGE > LIMITS.offset} onclick={() => (offset += PAGE)}>Next</button>
					</nav>
				{/if}
			</section>

			<aside class="card guidelines" id="community-guidelines" aria-labelledby="guidelines-title">
				<h2 id="guidelines-title">Community guidelines</h2>
				<ul>
					<li>Ask specific questions and share useful context.</li>
					<li>Be generous with practical, respectful advice.</li>
					<li>Keep discussions focused on learning and IT careers.</li>
				</ul>
				<p>Explore ideas from students, early-career professionals, and people working across IT.</p>
			</aside>
		</div>
	</main>
	<footer class="community-footer">
		<div class="container">
			<a href="/">Industry Readiness</a>
			<a href="#community-guidelines">Community guidelines</a>
		</div>
	</footer>
</div>

<NewTopicModal bind:open={creating} defaultCategory={category} />

<style>
	.community-shell {
		--community-background: #f5f7fa;
		--community-ink: #172237;
		--community-muted: #526378;
		--community-border: #dce4ef;
		--community-blue: #2453bd;
		--community-tint: #e9efff;
		--community-tag: #edf2f8;
		display: flex;
		flex-direction: column;
		min-height: calc(100dvh - var(--nav-h));
		background: var(--community-background);
		color: var(--community-ink);
	}
	.container { max-width: 1180px; width: 100%; }
	.community-page { flex: 1; padding-block: 50px 72px; }
	.intro { display: flex; align-items: end; justify-content: space-between; gap: var(--space-5); margin-bottom: 34px; }
	.eyebrow { margin-bottom: 14px; color: var(--community-blue); font-size: 0.6875rem; font-weight: 700; letter-spacing: 0.14em; text-transform: uppercase; }
	h1 { margin-bottom: 9px; font-size: clamp(2.15rem, 4vw, 2.9rem); font-weight: 700; letter-spacing: -0.035em; line-height: 1.12; }
	.intro-copy { max-width: 660px; color: var(--community-muted); line-height: 1.6; }
	.create { flex: none; min-height: 44px; padding-inline: 18px; border-radius: 10px; font-size: 0.875rem; font-weight: 600; }

	.toolbar { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: var(--space-3); margin-bottom: 20px; }
	.search { position: relative; flex: 1 1 280px; max-width: 420px; }
	.search :global(svg) { position: absolute; left: 14px; top: 50%; transform: translateY(-50%); color: var(--community-muted); pointer-events: none; }
	.search .input { min-height: 46px; padding-left: 42px; border-color: var(--community-border); border-radius: 10px; font-size: 0.875rem; }
	.sort, .categories { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-2); }
	.sort > span { margin-right: 5px; color: var(--community-muted); font-size: 0.8125rem; }
	.sort button, .categories button {
		min-height: 36px;
		padding: 6px 12px;
		border: 1px solid transparent;
		border-radius: 8px;
		background: transparent;
		color: var(--community-muted);
		font: inherit;
		font-size: 0.8125rem;
		font-weight: 600;
		cursor: pointer;
	}
	.sort button:hover, .sort button[aria-pressed='true'] { background: var(--community-tint); color: var(--community-blue); }
	.categories { margin-bottom: 18px; }
	.categories button { border-color: var(--community-border); background: var(--color-card); }
	.categories button:hover, .categories button[aria-pressed='true'] { border-color: color-mix(in srgb, var(--community-blue) 25%, var(--community-border)); background: var(--community-tint); color: var(--community-blue); }

	.layout { display: grid; grid-template-columns: minmax(0, 1fr) 260px; align-items: start; gap: var(--space-5); }
	.discussion-card, .guidelines { border-color: var(--community-border); }
	.discussion-card { padding: 0; }
	.discussion-head { display: flex; justify-content: space-between; align-items: center; gap: var(--space-3); padding: 18px 23px; border-bottom: 1px solid var(--community-border); }
	.discussion-head h2, .guidelines h2 { font-size: 1rem; }
	.discussion-head .hint { color: var(--community-muted); }
	.feed-error, .loading { margin: var(--space-4); }
	.loading .skeleton { height: 60px; }
	.topics { margin: 0; padding: 0; list-style: none; transition: opacity 0.15s ease; }
	.topics li + li { border-top: 1px solid var(--community-border); }
	.topic { display: grid; gap: 12px; min-height: 95px; align-content: center; padding: 17px 23px; text-decoration: none; color: inherit; }
	.topics li:last-child .topic { border-radius: 0 0 var(--radius) var(--radius); }
	.topic:hover, .topic:focus-visible { background: var(--community-background); }
	.topic:focus-visible { outline-offset: -2px; }
	.topic-heading { display: flex; justify-content: space-between; align-items: flex-start; gap: var(--space-3); font-size: 0.9375rem; font-weight: 600; line-height: 1.4; overflow-wrap: anywhere; }
	.topic-heading :global(svg) { flex: none; color: var(--community-muted); }
	.metadata { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 10px; color: var(--community-muted); font-size: 0.75rem; }
	.category-badge { padding: 3px 8px; border-radius: 5px; background: var(--community-tag); color: var(--community-muted); font-size: 0.6875rem; font-weight: 600; }
	.author, .replies { display: inline-flex; align-items: center; gap: 6px; min-width: 0; overflow-wrap: anywhere; }
	.avatar { flex: none; width: 23px; height: 23px; display: grid; place-items: center; border-radius: 50%; background: var(--community-tag); font-size: 0.625rem; font-weight: 700; }
	.pagination { display: flex; justify-content: center; gap: var(--space-3); margin-top: var(--space-4); }

	.guidelines { padding: 22px; scroll-margin-top: calc(var(--nav-h) + 16px); }
	.guidelines ul { display: grid; gap: 10px; padding-inline-start: 17px; margin: 13px 0 20px; }
	.guidelines li, .guidelines p { color: var(--community-muted); font-size: 0.8125rem; line-height: 1.65; }
	.guidelines p { padding-top: 18px; border-top: 1px solid var(--community-border); }
	.community-footer { background: var(--color-card); border-top: 1px solid var(--community-border); }
	.community-footer .container { display: flex; justify-content: space-between; flex-wrap: wrap; gap: var(--space-3); padding-block: 26px; }
	.community-footer a { color: var(--community-muted); text-decoration: none; font-size: 0.8125rem; }
	.community-footer a:first-child { font-weight: 600; }
	.community-footer a:hover { color: var(--community-blue); text-decoration: underline; }

	@media (prefers-color-scheme: light) {
		.create { background: var(--community-blue); border-color: var(--community-blue); }
		.create:hover { background: #1d459f; border-color: #1d459f; }
	}
	@media (prefers-color-scheme: dark) {
		.community-shell { --community-background: var(--color-background); --community-ink: var(--color-foreground); --community-muted: var(--color-muted-foreground); --community-border: var(--color-border); --community-blue: var(--color-primary); --community-tint: var(--color-brand-tint); --community-tag: var(--color-muted); }
	}
	@media (max-width: 850px) {
		.layout { grid-template-columns: 1fr; }
	}
	@media (max-width: 560px) {
		.community-page { padding-block: 32px 40px; }
		.intro { flex-direction: column; align-items: flex-start; gap: var(--space-4); margin-bottom: var(--space-5); }
		.search { max-width: none; }
		.categories, .sort { gap: 5px; }
		.categories button, .sort button { padding-inline: 8px; }
		.discussion-head, .topic { padding-inline: 15px; }
	}
</style>
