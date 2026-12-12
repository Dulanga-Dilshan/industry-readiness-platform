import taxonomy from './skill-taxonomy.generated.json';

const ids: Readonly<Record<string, string>> = taxonomy.ids_by_label;

/** Identity for explicit skill labels. Keep unknown historical labels comparable. */
export function skillIdentity(label: string): string {
	const normalized = label.normalize('NFKC').replace(/[‐‑‒–—−]/g, '-').trim().replace(/\s+/g, ' ').toLowerCase();
	return Object.hasOwn(ids, normalized) ? `skill:${ids[normalized]}` : `label:${normalized}`;
}
