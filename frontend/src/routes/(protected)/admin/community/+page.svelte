<script lang="ts">
	import { api, ApiError } from '$lib/api';
	import { community } from '$lib/community';
	import DataState from '$lib/components/DataState.svelte';
	import { formatDateTime } from '$lib/format';
	import { resource } from '$lib/resource.svelte';
	import type { AdminOverview, AuditRow } from '$lib/types';

	const PAGE = 10;
	let draft = $state('');
	let search = $state('');
	let offset = $state(0);
	let selected = $state('');
	let busy = $state(false);
	let feedback = $state<{ text: string; error?: boolean }>();
	const overview = resource((signal) => api<AdminOverview>('/admin/overview', { signal }));
	const topics = resource((signal) => community.listTopics({ search, sort: 'latest', limit: PAGE, offset }, signal));
	const topic = resource((signal) => selected ? community.getTopic(selected, signal) : undefined);
	const activity = resource((signal) => api<AuditRow[]>('/admin/audit', { query: { action_prefix: 'community.', limit: 8 }, signal }));

	function searchTopics(event: SubmitEvent) {
		event.preventDefault();
		offset = 0;
		search = draft.trim();
	}

	async function remove(topicId: string, replyId?: string) {
		if (busy || !confirm(replyId ? 'Permanently remove this reply?' : 'Permanently remove this topic and all of its replies?')) return;
		busy = true;
		feedback = undefined;
		try {
			if (replyId) await community.deleteReply(replyId);
			else {
				await community.deleteTopic(topicId);
				selected = '';
			}
			feedback = { text: replyId ? 'Reply removed.' : 'Topic removed.' };
			overview.reload();
			topics.reload();
			topic.reload();
			activity.reload();
		} catch (err) {
			feedback = { text: err instanceof ApiError ? err.message : 'Could not remove this item.', error: true };
			if (err instanceof ApiError && err.status === 404) {
				topics.reload();
				topic.reload();
			}
		} finally {
			busy = false;
		}
	}
</script>

<svelte:head><title>Community Operations · Platform Admin</title></svelte:head>

<div class="stack">
	<div class="grid grid-2">
		<section class="card">
			<div class="card-head"><h2>Activity by category</h2></div>
			<DataState res={overview} height={100}>
				{#snippet children(data)}
					{#if data.community.length}
						<div class="table-wrap"><table>
							<thead><tr><th>Category</th><th>Topics</th><th>Replies</th></tr></thead>
							<tbody>{#each data.community as row (row.category)}<tr><td>{row.category}</td><td>{row.topics}</td><td>{row.replies}</td></tr>{/each}</tbody>
						</table></div>
					{:else}<p class="hint">No community activity recorded.</p>{/if}
				{/snippet}
			</DataState>
		</section>
		<section class="card">
			<div class="card-head"><h2>Recent moderation</h2><a href="/admin/audit">Audit log</a></div>
			<DataState res={activity} height={100}>
				{#snippet children(rows)}
					{#if rows.length}
						<ul class="records">{#each rows as row (row.id)}<li><strong>{row.action}</strong><span class="hint">{formatDateTime(row.created_at)}</span></li>{/each}</ul>
					{:else}<p class="hint">No moderation actions recorded.</p>{/if}
				{/snippet}
			</DataState>
		</section>
	</div>

	{#if feedback}<p class="alert" class:alert-error={feedback.error} role="status">{feedback.text}</p>{/if}
	<section class="card stack">
		<h2>Moderation review</h2>
		<form class="row wrap search" onsubmit={searchTopics}>
			<input class="input" type="search" aria-label="Search topics" placeholder="Search community topics" maxlength={100} bind:value={draft} />
			<button class="btn btn-primary">Search</button>
			{#if search}<button type="button" class="btn" onclick={() => { draft = search = ''; offset = 0; }}>Clear</button>{/if}
		</form>
		<DataState res={topics} height={160}>
			{#snippet children(data)}
				{#if data.items.length}
					<div class="table-wrap"><table>
						<thead><tr><th>Topic</th><th>Category</th><th>Replies</th><th>Review</th></tr></thead>
						<tbody>{#each data.items as item (item.id)}
							<tr><td>{item.title}<div class="hint">{item.author}</div></td><td>{item.category}</td><td>{item.replyCount}</td>
								<td><button class="btn btn-sm" disabled={busy} aria-pressed={selected === item.id} onclick={() => (selected = selected === item.id ? '' : item.id)}>{selected === item.id ? 'Close' : 'Review'}</button></td></tr>
						{/each}</tbody>
					</table></div>
				{:else}<p class="hint">No topics on this page.</p>{/if}
				{#if offset || offset + PAGE < data.total}
					<div class="row pagination">
						<button class="btn btn-sm" disabled={offset === 0 || topics.loading} onclick={() => (offset -= PAGE)}>Previous</button>
						<button class="btn btn-sm" disabled={offset + PAGE >= data.total || topics.loading} onclick={() => (offset += PAGE)}>Next</button>
					</div>
				{/if}
			{/snippet}
		</DataState>
		{#if selected}
			<div class="review stack" aria-label="Selected topic for moderation">
				<DataState res={topic} height={90}>
					{#snippet children(data)}
						{#if data.topic.id === selected}
							<div class="row wrap"><h3>{data.topic.title}</h3><span class="spacer"></span><button class="btn btn-sm btn-danger" disabled={busy || topic.loading} onclick={() => remove(data.topic.id)}>Remove topic</button></div>
							<p class="body">{data.topic.body}</p>
							{#each data.replies as reply (reply.id)}
								<div class="reply">
									<div class="row wrap"><strong>{reply.author}</strong><span class="spacer"></span><button class="btn btn-sm" disabled={busy || topic.loading} onclick={() => remove(data.topic.id, reply.id)}>Remove reply</button></div>
									<p class="body">{reply.body}</p>
								</div>
							{/each}
						{/if}
					{/snippet}
				</DataState>
			</div>
		{/if}
	</section>
</div>

<style>
	.search input { flex: 1 1 220px; max-width: 420px; }
	.records { display: grid; gap: var(--space-2); list-style: none; margin: 0; padding: 0; }
	.records li { display: flex; justify-content: space-between; flex-wrap: wrap; gap: var(--space-2); }
	.pagination { margin-top: var(--space-3); }
	.review { padding: var(--space-4); border: 1px solid var(--color-border); border-radius: var(--radius); background: var(--color-background); }
	.body { white-space: pre-wrap; overflow-wrap: anywhere; margin-top: var(--space-2); }
	.reply { padding-block: var(--space-3); border-top: 1px solid var(--color-border); }
</style>
