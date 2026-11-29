<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { auth } from '$lib/auth.svelte';
	import { community, LIMITS } from '$lib/community';
	import { ApiError } from '$lib/errors';
	import { formatDateTime, timeAgo } from '$lib/format';
	import { resource } from '$lib/resource.svelte';
	import { ArrowLeft, MessageCircle } from '@lucide/svelte';

	const id = $derived(page.params.id ?? '');
	const topic = resource((signal) => community.getTopic(id, signal));
	const discussion = $derived(topic.data?.topic.id === id ? topic.data : undefined);
	const isAdmin = $derived(auth.user?.role === 'admin');

	let body = $state('');
	let busy = $state(false);
	let error = $state('');
	let deleting = $state(false);
	let moderationError = $state('');
	const initial = (a: string) => (a[0] ?? '?').toUpperCase();

	async function reply(e: SubmitEvent) {
		e.preventDefault();
		if (busy || deleting || !auth.user || !body.trim()) return;
		const topicId = id;
		busy = true; error = '';
		try {
			await community.addReply(topicId, body.trim());
			if (id === topicId) {
				body = '';
				topic.reload();
			}
		} catch (err) {
			if (id === topicId) error = err instanceof ApiError ? err.message : 'Could not post your reply.';
		} finally { busy = false; }
	}

	async function remove(replyId?: string) {
		if (!isAdmin || deleting || busy) return;
		const message = replyId ? 'Delete this reply permanently?' : 'Delete this discussion and all its replies permanently?';
		if (!confirm(message)) return;
		const topicId = id;
		deleting = true;
		moderationError = '';
		try {
			if (replyId) {
				await community.deleteReply(replyId);
				if (id === topicId) topic.reload();
			} else {
				await community.deleteTopic(topicId);
				if (id === topicId) await goto('/community');
			}
		} catch (err) {
			if (id === topicId) {
				moderationError = err instanceof ApiError ? err.message : 'Could not complete the deletion.';
				if (err instanceof ApiError && err.status === 404) topic.reload();
			}
		} finally {
			deleting = false;
		}
	}
</script>

<svelte:head><title>{discussion ? `${discussion.topic.title} · ` : ''}Community · Industry Readiness</title></svelte:head>

<div class="page" style="max-width:820px">
	<a class="back" href="/community"><ArrowLeft size={16} aria-hidden="true" /> Community</a>

	{#if !topic.loading && topic.error?.status === 404}
		<div class="card empty" style="margin-top:var(--space-4)">
			<h3>Discussion not found</h3>
			<p>{topic.error.message}</p>
			<a class="btn" style="margin-top:12px" href="/community">Back to Community</a>
		</div>
	{:else}
		{#if !topic.loading && topic.error}
			<div class="alert alert-error row" role="alert"><span>{topic.error.message}</span><span class="spacer"></span><button class="btn btn-sm" onclick={() => topic.reload()}>Retry</button></div>
		{/if}
		{#if moderationError}<div class="alert alert-error" role="alert">{moderationError}</div>{/if}
		{#if discussion}
			{@const d = discussion}
			<div aria-busy={topic.loading}>
				<article class="card post">
					<div class="row">
						<span class="badge cat">{d.topic.category}</span>
						{#if isAdmin}
							<span class="spacer"></span>
							<button class="btn btn-sm" disabled={deleting || busy || topic.loading} onclick={() => remove()}>Delete discussion</button>
						{/if}
					</div>
					<h1>{d.topic.title}</h1>
					<div class="byline"><span class="avatar" aria-hidden="true">{initial(d.topic.author)}</span><span><strong>{d.topic.author}</strong> · <time title={formatDateTime(new Date(d.topic.createdAt).toISOString())}>{timeAgo(d.topic.createdAt)}</time></span></div>
					<div class="text">{d.topic.body}</div>
				</article>

				<h2 class="replies-h"><MessageCircle size={18} aria-hidden="true" /> {d.replies.length} {d.replies.length === 1 ? 'reply' : 'replies'}</h2>

				<ol class="replies">
					{#each d.replies as r (r.id)}
						<li class="reply">
							<span class="avatar" aria-hidden="true">{initial(r.author)}</span>
							<div class="rbody">
								<div class="rmeta row wrap">
									<span><strong>{r.author}</strong> · <time title={formatDateTime(new Date(r.createdAt).toISOString())}>{timeAgo(r.createdAt)}</time></span>
									{#if isAdmin}
										<span class="spacer"></span>
										<button class="btn btn-sm" aria-label="Delete reply by {r.author}" disabled={deleting || busy || topic.loading} onclick={() => remove(r.id)}>Delete reply</button>
									{/if}
								</div>
								<div class="text">{r.body}</div>
							</div>
						</li>
					{/each}
				</ol>

				<section class="card composer" aria-label="Write a reply">
					{#if auth.user}
						<form class="stack-sm" onsubmit={reply}>
							{#if error}<div class="alert alert-error" role="alert">{error}</div>{/if}
							<label for="reply" class="label">Your reply</label>
							<textarea id="reply" class="input" rows="4" maxlength={LIMITS.reply} placeholder="Share your thoughts or an answer" bind:value={body}></textarea>
							<div class="row"><span class="hint">{body.length}/{LIMITS.reply}</span><span class="spacer"></span>
								<button class="btn btn-primary" disabled={busy || deleting || !body.trim()}>{busy ? 'Posting…' : 'Post reply'}</button></div>
						</form>
					{:else}
						<div class="row wrap"><span class="muted">Log in to join the discussion.</span><span class="spacer"></span>
							<a class="btn btn-outline btn-sm" href="/login?next=/community/{id}">Log in</a><a class="btn btn-primary btn-sm" href="/register">Create account</a></div>
					{/if}
				</section>
			</div>
		{:else if topic.loading || !topic.error}
			<div class="skeleton" style="height:260px" aria-busy="true"></div>
		{/if}
	{/if}
</div>

<style>
	.back { display: inline-flex; align-items: center; gap: 6px; color: var(--color-muted-foreground); text-decoration: none; font-weight: 500; margin-bottom: var(--space-4); }
	.back:hover { color: var(--color-primary); }
	.post { padding: var(--space-6); box-shadow: var(--shadow-card); }
	.post h1 { margin: 12px 0 16px; font-size: 1.75rem; line-height: 1.25; letter-spacing: -0.01em; overflow-wrap: anywhere; }
	.cat { background: var(--color-brand-tint); color: var(--color-primary); }
	.byline { display: flex; align-items: center; gap: 10px; color: var(--color-muted-foreground); font-size: 0.9375rem; margin-bottom: var(--space-4); }
	.avatar { flex: none; width: 34px; height: 34px; border-radius: 50%; display: grid; place-items: center; background: var(--color-brand-tint); color: var(--color-primary); font-weight: 600; }
	.text { white-space: pre-wrap; overflow-wrap: anywhere; line-height: 1.7; }
	.replies-h { display: flex; align-items: center; gap: 8px; margin: var(--space-6) 0 var(--space-4); }
	.replies { list-style: none; margin: 0 0 var(--space-5); padding: 0; display: flex; flex-direction: column; gap: var(--space-3); }
	.reply { display: flex; gap: 12px; padding: 16px 18px; background: var(--color-card); border: 1px solid var(--color-border); border-radius: 14px; }
	.rbody { min-width: 0; flex: 1; }
	.rmeta { font-size: 0.875rem; color: var(--color-muted-foreground); margin-bottom: 6px; }
	.composer { padding: var(--space-5); }
</style>
