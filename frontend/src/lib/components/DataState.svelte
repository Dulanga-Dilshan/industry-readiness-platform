<script lang="ts" generics="T">
	import type { Snippet } from 'svelte';
	import type { Resource } from '$lib/resource.svelte';
	import { Database, RefreshCw } from '@lucide/svelte';

	let { res, height = 200, children }: { res: Resource<T>; height?: number; children: Snippet<[T]> } = $props();
</script>

{#if res.error?.code === 'no_data'}
	<div class="empty">
		<Database size={28} aria-hidden="true" />
		<h3>Data is being collected</h3>
		<p>The first scrape hasn't finished yet. Please check back soon.</p>
	</div>
{:else if res.error && res.data === undefined}
	<div class="alert alert-error" role="alert">
		<div class="row">
			<span>{res.error.message}</span>
			<span class="spacer"></span>
			<button class="btn btn-sm" onclick={() => res.reload()}><RefreshCw size={14} aria-hidden="true" /> Retry</button>
		</div>
	</div>
{:else if res.data === undefined}
	<div class="skeleton" style="height: {height}px" aria-busy="true"></div>
{:else}
	<div style:opacity={res.loading ? 0.6 : 1} style="transition: opacity 0.15s">
		{@render children(res.data)}
	</div>
{/if}
