// Hand-written from FRONTEND_API_GUIDE.md. For the full generated set run `npm run types:gen`
// (writes src/lib/api-types.ts) and gradually replace these where useful.

export const CLUSTERS = [
	'Software Engineering',
	'DevOps/Cloud',
	'Cybersecurity',
	'Networking & Infrastructure',
	'Data & AI'
] as const;
export type ClusterName = (typeof CLUSTERS)[number];

export const WINDOWS = [
	{ value: '24h', label: '24 hours' },
	{ value: '30d', label: '30 days' },
	{ value: '6m', label: '6 months' },
	{ value: '1y', label: '1 year' }
] as const;
export type Window = (typeof WINDOWS)[number]['value'];

export interface TokenInfo { access_token: string; expires_in: number }
export interface User { id: string; email: string; role: 'student' | 'admin'; created_at: string }

export type University = 'vavuniya' | 'other' | 'not_enrolled';
export type Faculty = 'technological_studies' | 'applied_science' | 'business_studies';

export interface AcademicProfile {
	university: University | null;
	university_name: string | null;
	faculty: Faculty | null;
	current_semester: string | null;
	target_cluster: ClusterName | null;
}

export interface Profile extends AcademicProfile {
	self_assessed_skills: string[];
	goals: string[];
	constraints: string[];
}

export interface ClusterDemand { as_of: string; items: { cluster: ClusterName; count: number; share_pct: number }[] }
export interface TopSkills { as_of: string; items: { skill: string; count: number }[] }
export interface DemandTrend { as_of: string; series: { period: string; count: number }[] }

export interface Job {
	key: string;
	title: string;
	company: string;
	link: string; // apply page on the source site
	company_logo_url?: string | null;
	cluster?: string;
	skills?: string[];
	location?: string;
	posted_at?: string;
	collected_at?: string;
	description?: string; // only on the detail route
}
export interface JobList { as_of?: string; total: number; items: Job[] }
export interface JobDetail { job: Job }

export interface IngestRun {
	id: number;
	started_at: string;
	finished_at: string | null;
	status: 'running' | 'success' | 'partial' | 'failed';
	triggered_by: 'schedule' | 'admin';
	total: number;
	new_jobs: number;
	per_source_counts: Record<string, number>;
	errors: Record<string, string>;
}
export interface AuditRow {
	id: number;
	user_id: string | null;
	action: string;
	target: string | null;
	before: unknown;
	after: unknown;
	created_at: string;
}
export interface AdminOverview {
	jobs: number;
	community: { category: string; topics: number; replies: number }[];
}
export interface SettingSpec { type: string; default: unknown; min: number | null; max: number | null; description: string }
export interface SettingsResponse { settings: Record<string, number | boolean>; specs: Record<string, SettingSpec> }
export interface ReadyResponse {
	status: 'ok' | 'degraded' | 'down';
	checks: Record<'postgres' | 'redis' | 'scraper' | 'advisor', { ok: boolean; detail: string | null }>;
}
