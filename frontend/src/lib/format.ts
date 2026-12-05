const dateFmt = new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', year: 'numeric' });
const dateTimeFmt = new Intl.DateTimeFormat('en-GB', { dateStyle: 'medium', timeStyle: 'short' });

export const formatDate = (iso?: string | null) => (iso ? dateFmt.format(new Date(iso)) : '—');
export const formatDateTime = (iso?: string | null) => (iso ? dateTimeFmt.format(new Date(iso)) : '—');

export function relativeDays(iso?: string | null): string {
	if (!iso) return '—';
	const days = Math.floor((Date.now() - new Date(iso).getTime()) / 86_400_000);
	if (days <= 0) return 'Today';
	if (days === 1) return 'Yesterday';
	if (days < 30) return `${days} days ago`;
	return formatDate(iso);
}

/** True when data is older than ~48 hours. */
export const isStale = (asOf?: string | null) =>
	!!asOf && Date.now() - new Date(asOf).getTime() > 48 * 3_600_000;

/** "just now", "5 min ago", "3 h ago", "2 days ago", else a date. Accepts epoch ms or an ISO string. */
export function timeAgo(t: number | string): string {
	const ms = typeof t === 'number' ? t : new Date(t).getTime();
	const s = Math.max(0, (Date.now() - ms) / 1000);
	if (s < 60) return 'just now';
	if (s < 3600) return `${Math.floor(s / 60)} min ago`;
	if (s < 86_400) return `${Math.floor(s / 3600)} h ago`;
	if (s < 30 * 86_400) return `${Math.floor(s / 86_400)} day${Math.floor(s / 86_400) === 1 ? '' : 's'} ago`;
	return formatDate(new Date(ms).toISOString());
}
