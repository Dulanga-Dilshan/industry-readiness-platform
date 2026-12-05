<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { chat, type Conversation } from '$lib/chat.svelte';
	import { SquarePen, Ellipsis, Pencil, Trash2, PanelLeftClose } from '@lucide/svelte';

	let { onclose }: { onclose: () => void } = $props();

	const openChatId = $derived(page.url.pathname === '/advisor' ? page.url.searchParams.get('c') : null);

	// titles only: no message previews
	const groups = $derived.by(() => {
		const d = new Date();
		const today = new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
		const buckets: { label: string; items: Conversation[] }[] = [
			{ label: 'Today', items: [] },
			{ label: 'Previous 7 days', items: [] },
			{ label: 'Older', items: [] }
		];
		for (const c of chat.history) {
			(c.updatedAt >= today ? buckets[0] : c.updatedAt >= today - 7 * 86_400_000 ? buckets[1] : buckets[2]).items.push(c);
		}
		return buckets.filter((b) => b.items.length);
	});

	let menuFor = $state<string | null>(null);
	let renaming = $state<string | null>(null);
	let renameValue = $state('');
	let confirmDelete = $state<string | null>(null);

	const closeMenus = () => { menuFor = null; confirmDelete = null; };
	function startRename(c: Conversation) { renaming = c.id; renameValue = c.title; closeMenus(); }
	function commitRename() { if (renaming) chat.rename(renaming, renameValue); renaming = null; }
	function focusSelect(n: HTMLInputElement) { n.focus(); n.select(); }
	async function removeChat(id: string) {
		const wasOpen = openChatId === id;
		chat.remove(id);
		closeMenus();
		if (wasOpen) await goto('/advisor');
	}
</script>

<svelte:window onclick={closeMenus} onkeydown={(e) => { if (e.key === 'Escape') closeMenus(); }} />

<aside class="history" aria-label="Chat history">
	<div class="head">
		<h2>Chats</h2>
		<span class="row" style="gap:2px">
			<a href="/advisor" class="icon-btn" aria-label="New chat" title="New chat"><SquarePen size={16} aria-hidden="true" /></a>
			<button class="icon-btn" onclick={onclose} aria-label="Hide chat history" title="Hide chat history"><PanelLeftClose size={16} aria-hidden="true" /></button>
		</span>
	</div>

	<div class="list">
		{#if groups.length === 0}<p class="note">Your conversations will appear here.</p>{/if}
		{#each groups as g (g.label)}
			<h3 class="group">{g.label}</h3>
			{#each g.items as c (c.id)}
				<div class="row-item" class:active={openChatId === c.id}>
					{#if renaming === c.id}
						<input class="rename" use:focusSelect bind:value={renameValue} maxlength="80" aria-label="Chat title"
							onclick={(e) => e.stopPropagation()} onblur={commitRename}
							onkeydown={(e) => { if (e.key === 'Enter') commitRename(); if (e.key === 'Escape') renaming = null; }} />
					{:else}
						<a href="/advisor?c={c.id}" class="chat-link" title={c.title} aria-current={openChatId === c.id ? 'page' : undefined}>{c.title}</a>
						<button class="more" aria-label="Options for {c.title}" aria-haspopup="menu" aria-expanded={menuFor === c.id}
							onclick={(e) => { e.stopPropagation(); confirmDelete = null; menuFor = menuFor === c.id ? null : c.id; }}>
							<Ellipsis size={16} aria-hidden="true" />
						</button>
						{#if menuFor === c.id}
							<div class="menu" role="menu" tabindex="-1" onclick={(e) => e.stopPropagation()} onkeydown={() => {}}>
								<button role="menuitem" onclick={() => startRename(c)}><Pencil size={15} aria-hidden="true" /> Rename</button>
								{#if confirmDelete === c.id}
									<button role="menuitem" class="danger" onclick={() => removeChat(c.id)}><Trash2 size={15} aria-hidden="true" /> Confirm delete</button>
								{:else}
									<button role="menuitem" class="danger" onclick={() => (confirmDelete = c.id)}><Trash2 size={15} aria-hidden="true" /> Delete</button>
								{/if}
							</div>
						{/if}
					{/if}
				</div>
			{/each}
		{/each}
	</div>
	{#if groups.length}<p class="local">Saved in this browser only</p>{/if}
</aside>

<style>
	.history { width: 280px; flex: none; height: 100%; display: flex; flex-direction: column; background: var(--color-card); border-right: 1px solid var(--color-border); padding: 14px 10px 0; }
	.head { display: flex; align-items: center; justify-content: space-between; padding: 0 4px 6px 12px; }
	.head h2 { font-size: 0.8125rem; font-weight: 600; color: var(--color-muted-foreground); }
	.icon-btn { display: inline-flex; align-items: center; justify-content: center; width: 32px; height: 32px; border-radius: 8px; border: 0; background: transparent; color: var(--color-muted-foreground); cursor: pointer; text-decoration: none; transition: background-color 0.15s ease, color 0.15s ease; }
	.icon-btn:hover { background: var(--color-muted); color: var(--color-foreground); }
	.list { flex: 1; min-height: 0; overflow-y: auto; padding-bottom: 8px; }
	.group { font-size: 0.75rem; font-weight: 500; color: var(--color-muted-foreground); padding: 14px 12px 4px; }
	.note, .local { font-size: 0.8125rem; color: var(--color-muted-foreground); padding: 12px; }
	.local { font-size: 0.75rem; padding: 6px 12px 12px; }
	.row-item { position: relative; display: flex; align-items: center; border-radius: 8px; }
	.row-item:hover, .row-item.active { background: var(--color-muted); }
	.chat-link { flex: 1; min-width: 0; padding: 0 12px; height: 36px; line-height: 36px; font-size: 0.9375rem; color: var(--color-foreground); text-decoration: none; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
	.more { width: 28px; height: 28px; margin-right: 4px; display: none; align-items: center; justify-content: center; border: 0; border-radius: 6px; background: transparent; color: var(--color-muted-foreground); cursor: pointer; }
	.more:hover { background: var(--color-border); color: var(--color-foreground); }
	.row-item:hover .more, .row-item:focus-within .more, .more[aria-expanded='true'] { display: inline-flex; }
	.rename { margin: 2px 4px; width: calc(100% - 8px); height: 32px; padding: 0 8px; font: inherit; font-size: 0.9375rem; color: var(--color-foreground); background: var(--color-card); border: 1px solid var(--color-primary); border-radius: 6px; }
	.menu { position: absolute; right: 4px; top: 100%; z-index: 40; min-width: 168px; padding: 4px; background: var(--color-card); border: 1px solid var(--color-border); border-radius: 10px; box-shadow: 0 8px 24px rgb(0 0 0 / 0.12); }
	.menu button { display: flex; align-items: center; gap: 10px; width: 100%; height: 36px; padding: 0 10px; border: 0; border-radius: 6px; background: transparent; font: inherit; font-size: 0.9375rem; color: var(--color-foreground); cursor: pointer; text-align: left; }
	.menu button:hover { background: var(--color-muted); }
	.menu .danger { color: var(--color-destructive); }
</style>
