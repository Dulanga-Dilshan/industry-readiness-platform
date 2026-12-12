<script lang="ts">
	import { type AcademicSelection } from '$lib/academic-profile';
	import { CLUSTERS, type Faculty, type University } from '$lib/types';

	let { selection = $bindable(), requireSelection = false }: {
		selection: AcademicSelection;
		requireSelection?: boolean;
	} = $props();

	const universities = [
		{ value: 'vavuniya', label: 'Yes, University of Vavuniya' },
		{ value: 'other', label: 'I attend another university' },
		{ value: 'not_enrolled', label: 'I’m not at university' }
	] satisfies { value: University; label: string }[];
	const faculties = [
		{ value: 'technological_studies', label: 'Technological Studies' },
		{ value: 'applied_science', label: 'Applied Science' },
		{ value: 'business_studies', label: 'Business Studies' }
	] satisfies { value: Faculty; label: string }[];
</script>

<fieldset class="options">
	<legend>Are you at the University of Vavuniya?</legend>
	{#each universities as option (option.value)}
		<label class="choice">
			<input type="radio" name="university" value={option.value} bind:group={selection.university} required={requireSelection} />
			<span>{option.label}</span>
		</label>
	{/each}
</fieldset>

{#if selection.university === 'vavuniya'}
	<fieldset class="options">
		<legend>Which faculty are you in?</legend>
		{#each faculties as option (option.value)}
			<label class="choice">
				<input type="radio" name="faculty" value={option.value} bind:group={selection.faculty} required />
				<span>{option.label}</span>
			</label>
		{/each}
	</fieldset>
	{#if selection.faculty === 'technological_studies'}
		<fieldset class="options">
			<legend>Current semester</legend>
			<div class="semester">
				<label class="field">
					<span>Year</span>
					<select class="input" bind:value={selection.year} required>
						<option value="" disabled>Select year</option>
						{#each ['1', '2', '3', '4'] as year (year)}
							<option value={year}>Year {year}</option>
						{/each}
					</select>
				</label>
				<label class="field">
					<span>Semester</span>
					<select class="input" bind:value={selection.term} required>
						<option value="" disabled>Select semester</option>
						<option value="1">Semester 1</option>
						<option value="2">Semester 2</option>
					</select>
				</label>
			</div>
		</fieldset>
	{/if}
{:else if selection.university === 'other'}
	<label class="field">
		<span>University name</span>
		<input class="input" bind:value={selection.universityName} maxlength="120" required />
	</label>
{/if}

{#if !requireSelection || (selection.university && (selection.university !== 'vavuniya' || selection.faculty))}
<label class="field">
	<span>Target career cluster</span>
	<select class="input" bind:value={selection.target}>
		<option value="">Not decided yet</option>
		{#each CLUSTERS as cluster (cluster)}<option value={cluster}>{cluster}</option>{/each}
	</select>
</label>
{/if}

<style>
	.options { display: grid; gap: var(--space-2); margin: 0; padding: 0; border: 0; min-inline-size: 0; }
	legend { font-weight: 600; margin-bottom: var(--space-2); padding: 0; }
	.choice {
		display: flex; align-items: center; gap: var(--space-3); padding: var(--space-3);
		border: 1px solid var(--color-border); border-radius: var(--radius); cursor: pointer;
	}
	.choice:has(input:checked) {
		border-color: var(--color-accent);
		background: color-mix(in srgb, var(--color-accent) 10%, var(--color-card));
	}
	.choice:focus-within { outline: 2px solid var(--color-accent); outline-offset: 2px; }
	.choice input { flex-shrink: 0; accent-color: var(--color-accent); }
	.semester { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--space-3); }
</style>
