<script lang="ts">
	import { Compass } from '@lucide/svelte';
	let { children } = $props();
</script>

<main style="min-height:100vh;display:grid;place-items:center;padding:var(--space-5)">
	<div style="width:100%;max-width:400px" class="stack">
		<div class="row" style="justify-content:center;gap:10px">
			<Compass size={28} color="var(--color-primary)" aria-hidden="true" />
			<h1>Industry Readiness</h1>
		</div>
		<div class="card" style="padding:var(--space-5)">
			{@render children()}
		</div>
	</div>
</main>
