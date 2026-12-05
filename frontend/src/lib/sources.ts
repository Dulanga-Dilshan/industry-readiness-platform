export interface Source { title: string; url?: string }

const URL_KEYS = ['url', 'link', 'href', 'uri', 'source_url', 'web_url', 'page_url', 'permalink', 'source'];
const TITLE_KEYS = ['title', 'name', 'label', 'headline', 'document', 'filename', 'file', 'text'];
const NESTED_KEYS = ['metadata', 'meta', 'source', 'document', 'doc'];
const LIST_KEYS = ['sources', 'items', 'results', 'documents'];
const FIND_URL = /https?:\/\/[^\s)>\]"']+/i;

/** Only ever allow http(s): anything else (javascript:, data:, relative paths) is not made clickable. */
export function safeHttpUrl(v: unknown): string | undefined {
	if (typeof v !== 'string') return undefined;
	const m = v.trim().match(FIND_URL);
	if (!m) return undefined;
	try {
		const u = new URL(m[0].replace(/[.,;:]+$/, ''));
		return u.protocol === 'http:' || u.protocol === 'https:' ? u.href : undefined;
	} catch {
		return undefined;
	}
}

export function hostOf(url?: string) {
	try { return new URL(url ?? '').hostname.replace(/^www\./, ''); } catch { return ''; }
}

const str = (v: unknown) => (typeof v === 'string' && v.trim() ? v.trim() : '');

function one(raw: unknown): Source | null {
	if (typeof raw === 'string') {
		const url = safeHttpUrl(raw);
		const title = raw.replace(FIND_URL, '').replace(/[\s\-–:()[\]]+$/g, '').trim();
		return url || title ? { title: title || hostOf(url) || 'Source', url } : null;
	}
	if (!raw || typeof raw !== 'object') return null;
	const r = raw as Record<string, unknown>;

	// the advisor's payload shape is not fixed by the backend contract, so look in the likely places
	let url: string | undefined;
	for (const k of URL_KEYS) if ((url = safeHttpUrl(r[k]))) break;
	if (!url) {
		for (const k of NESTED_KEYS) {
			const n = r[k];
			if (n && typeof n === 'object') {
				for (const k2 of URL_KEYS) if ((url = safeHttpUrl((n as Record<string, unknown>)[k2]))) break;
			}
			if (url) break;
		}
	}
	if (!url) for (const v of Object.values(r)) if ((url = safeHttpUrl(v))) break; // any string value that is a URL

	let title = '';
	for (const k of TITLE_KEYS) if ((title = str(r[k]))) break;
	if (title && !url) url = safeHttpUrl(title); // "Some page - https://..."
	if (title) title = title.replace(FIND_URL, '').replace(/[\s\-–:()[\]]+$/g, '').trim();
	if (!title) title = hostOf(url) || 'Source';
	return { title: title.slice(0, 160), url };
}

/** Accepts one source, a list, or a wrapper object, and returns clean `{title, url?}` entries. */
export function normalizeSources(d: unknown): Source[] {
	if (Array.isArray(d)) return d.flatMap(normalizeSources);
	if (d && typeof d === 'object') {
		const r = d as Record<string, unknown>;
		if ('value' in r) return normalizeSources(r.value);
		for (const k of LIST_KEYS) if (Array.isArray(r[k])) return (r[k] as unknown[]).flatMap(normalizeSources);
	}
	const s = one(d);
	return s ? [s] : [];
}
