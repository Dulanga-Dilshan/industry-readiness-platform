<script lang="ts">
	import { X } from '@lucide/svelte';

	interface Props {
		label: string;
		values: string[];
		max: number;
		maxLength: number;
		placeholder?: string;
		suggestions?: string[];
		hint?: string;
	}
	let { label, values = $bindable(), max, maxLength, placeholder = 'Type and press Enter', suggestions = [], hint }: Props = $props();

	const id = $props.id();
	let draft = $state('');
	const full = $derived(values.length >= max);

	function add() {
		const v = draft.trim().slice(0, maxLength);
		if (!v || full) return;
		if (!values.some((x) => x.toLowerCase() === v.toLowerCase())) values = [...values, v];
		draft = '';
	}
	const remove = (i: number) => (values = values.filter((_, idx) => idx !== i));
</script>

<div class="field">
	<label for={id}>{label} <span class="hint">({values.length}/{max})</span></label>
	<div class="row wrap" style="gap: 6px">
		{#each values as v, i (v)}
			<span class="badge">
				{v}
				<button class="btn btn-ghost" style="min-height:20px;width:20px;padding:0" aria-label="Remove {v}" onclick={() => remove(i)}>
					<X size={12} aria-hidden="true" />
				</button>
			</span>
		{/each}
	</div>
	<div class="row">
		<input
			{id}
			class="input"
			bind:value={draft}
			{placeholder}
			maxlength={maxLength}
			disabled={full}
			list={suggestions.length ? `${id}-list` : undefined}
			onkeydown={(e) => {
				if (e.key === 'Enter') { e.preventDefault(); add(); }
			}}
		/>
		<button type="button" class="btn" onclick={add} disabled={full || !draft.trim()}>Add</button>
	</div>
	{#if suggestions.length}
		<datalist id="{id}-list">{#each suggestions as s (s)}<option value={s}></option>{/each}</datalist>
	{/if}
	{#if hint}<span class="hint">{hint}</span>{/if}
</div>
