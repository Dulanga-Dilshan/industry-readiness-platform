import { ApiError } from './errors';
import type { CVComparison } from './cvs';
import { normalizeSources, safeHttpUrl, type Source } from './sources';
import { streamAsk } from './chat-socket';
import type { Job } from './types';

export type { Source };

export interface ChatMessage {
	id: string;
	role: 'user' | 'assistant';
	text: string;
	status?: string;
	corrected?: string;
	sources: Source[];
	notes: string[];
	usedTools?: boolean;
	tools?: string[];
	streaming?: boolean;
	comparison?: { jobTitle: string; company: string; result: CVComparison };
	error?: { code: string; message: string; retryable: boolean };
}

export interface Conversation {
	id: string;
	title: string;
	/** Backend session id: the advisor keeps only the last few turns of context per session. */
	sessionId: string | null;
	messages: ChatMessage[];
	createdAt: number;
	updatedAt: number;
}

const MAX_CONVERSATIONS = 50;
const uid = () => (globalThis.crypto?.randomUUID?.() ?? Math.random().toString(36).slice(2) + Date.now().toString(36));

/** Read the first string among likely keys; the advisor's payload shapes aren't fixed by the backend contract. */
const pick = (d: Record<string, unknown>, keys: string[]) => {
	for (const k of keys) if (typeof d[k] === 'string' && d[k]) return d[k] as string;
	return '';
};
const titleFrom = (q: string) => (q.length > 48 ? q.slice(0, 48).trimEnd() + '…' : q);

/**
 * Conversations live in this browser only (the backend has no chat-history API). They are stored per user in
 * localStorage. Which conversation is open is decided by the URL (`/advisor?c=<id>`).
 */
class ChatStore {
	conversations = $state<Conversation[]>([]);
	activeId = $state<string | null>(null);
	busy = $state(false);
	cooldown = $state(0);
	private ctl?: AbortController;
	private key = '';
	private cooldownTimer?: ReturnType<typeof setInterval>;

	get active(): Conversation | null {
		return this.conversations.find((c) => c.id === this.activeId) ?? null;
	}
	get messages(): ChatMessage[] {
		return this.active?.messages ?? [];
	}
	/** Newest first, hiding conversations that never got a message. */
	get history(): Conversation[] {
		return this.conversations.filter((c) => c.messages.length > 0).sort((a, b) => b.updatedAt - a.updatedAt);
	}

	load(userId: string) {
		const key = `chats:${userId}`;
		if (key === this.key) return;
		this.reset();
		this.key = key;
		try {
			const saved = JSON.parse(localStorage.getItem(key) ?? '[]') as Array<
				Omit<Conversation, 'messages'> & { messages: (ChatMessage & { prompt?: string })[] }
			>;
			this.conversations = saved
				.filter((c) => c?.id && Array.isArray(c.messages) && c.messages.length > 0)
				.map((c) => ({ ...c, messages: c.messages.map(({ prompt: _oldComparePrompt, ...m }) => ({
					...m, streaming: false, sources: m.sources ?? [], notes: m.notes ?? []
				})) }));
		} catch {
			this.conversations = [];
		}
	}

	private persist() {
		if (!this.key) return;
		try {
			const keep = this.history.slice(0, MAX_CONVERSATIONS);
			this.conversations = this.conversations.filter((c) => keep.includes(c) || c.id === this.activeId);
			localStorage.setItem(this.key, JSON.stringify(keep));
		} catch {
			/* storage full or unavailable */
		}
	}

	/** Switch the open conversation (called from the URL). Switching mid-answer stops that answer. */
	open(id: string | null) {
		if (id === this.activeId) return;
		if (this.busy) this.stop();
		this.activeId = id && this.conversations.some((c) => c.id === id) ? id : null;
	}

	/** Create an empty conversation and make it the open one; returns its id so the caller can put it in the URL. */
	ensureConversation(): string {
		if (this.active) return this.active.id;
		const now = Date.now();
		this.conversations.push({ id: uid(), title: 'New chat', sessionId: null, messages: [], createdAt: now, updatedAt: now });
		this.activeId = this.conversations[this.conversations.length - 1].id;
		return this.activeId;
	}

	/** Open a completed report locally. Follow-up chat uses a fresh backend session. */
	addCvComparison(job: Job, result: CVComparison): string {
		const id = uid();
		const now = Date.now();
		const url = safeHttpUrl(job.link);
		this.open(null);
		this.conversations.push({
			id,
			title: `CV guide · ${job.title}`.slice(0, 80),
			sessionId: null,
			createdAt: now,
			updatedAt: now,
			messages: [{
				id: uid(),
				role: 'assistant',
				text: '',
				sources: url ? [{ title: 'Original job posting', url }] : [],
				notes: [],
				comparison: { jobTitle: job.title, company: job.company, result }
			}]
		});
		this.activeId = id;
		this.persist();
		return id;
	}

	rename(id: string, title: string) {
		const c = this.conversations.find((x) => x.id === id);
		const t = title.trim();
		if (c && t) { c.title = t.slice(0, 80); this.persist(); }
	}

	remove(id: string) {
		if (id === this.activeId) { this.stop(); this.activeId = null; }
		this.conversations = this.conversations.filter((c) => c.id !== id);
		this.persist();
	}

	private startCooldown(seconds: number) {
		clearInterval(this.cooldownTimer);
		this.cooldown = seconds;
		this.cooldownTimer = setInterval(() => {
			this.cooldown = Math.max(0, this.cooldown - 1);
			if (this.cooldown === 0) clearInterval(this.cooldownTimer);
		}, 1000);
	}

	async send(question: string) {
		const q = question.trim();
		const conv = this.active;
		if (!q || !conv || this.busy || this.cooldown > 0) return;

		if (conv.messages.length === 0) conv.title = titleFrom(q);
		conv.messages.push({ id: uid(), role: 'user', text: q, sources: [], notes: [] });
		conv.messages.push({ id: uid(), role: 'assistant', text: '', sources: [], notes: [], streaming: true });
		const a = conv.messages[conv.messages.length - 1];
		conv.updatedAt = Date.now();
		this.busy = true;
		const controller = new AbortController();
		this.ctl = controller;

		try {
			await streamAsk(
				q,
				conv.sessionId,
				{
					onSession: (id) => { if (this.ctl === controller) conv.sessionId = id; },
					onEvent: (event, d) => {
						if (this.ctl !== controller) return;
						switch (event) {
							case 'status': a.status = pick(d, ['text', 'message', 'status']) || a.status; break;
							case 'rerouting': a.status = 'Switching to another model…'; break;
							case 'corrected': a.corrected = pick(d, ['text', 'corrected', 'question', 'query']); break;
							case 'token': a.text += typeof d.text === 'string' ? d.text : ''; break;
							case 'reset': a.text = ''; break; // advisor is rewriting: discard what we showed
							case 'source': {
								for (const s of normalizeSources(d)) {
									if (!a.sources.some((x) => (x.url ?? x.title) === (s.url ?? s.title))) a.sources.push(s);
								}
								break;
							}
							case 'tool': {
								a.usedTools = true;
								const t = pick(d, ['name', 'tool', 'label', 'text', 'message']);
								if (t && !(a.tools ??= []).includes(t)) a.tools.push(t);
								break;
							}
							case 'note': {
								const n = pick(d, ['text', 'message', 'note']);
								if (n) a.notes.push(n);
								break;
							}
							case 'error':
								a.error = {
									code: String(d.code ?? 'error'),
									message: String(d.message ?? 'Something went wrong.'),
									retryable: Boolean(d.retryable)
								};
								break;
							case 'done': break;
						}
					}
				},
				controller.signal
			);
		} catch (e) {
			if (this.ctl !== controller) return;
			if (e instanceof DOMException && e.name === 'AbortError') {
				/* user pressed Stop or switched chat: keep the partial answer */
			} else if (e instanceof ApiError) {
				a.error = { code: e.code, message: e.message, retryable: e.status !== 422 };
				if (e.status === 429) this.startCooldown(e.retryAfter ?? 10);
			} else {
				a.error = { code: 'network_error', message: 'Connection lost. Please try again.', retryable: true };
			}
		} finally {
			a.streaming = false;
			a.status = undefined;
			conv.updatedAt = Date.now();
			if (this.ctl === controller) {
				this.busy = false;
				this.ctl = undefined;
				this.persist();
			}
		}
	}

	stop() {
		this.ctl?.abort();
	}

	/** Ask the last question again (drops the previous answer). */
	retry() {
		const conv = this.active;
		if (!conv || this.busy) return;
		const idx = conv.messages.map((m) => m.role).lastIndexOf('user');
		if (idx < 0) return;
		const m = conv.messages[idx];
		conv.messages = conv.messages.slice(0, idx);
		void this.send(m.text);
	}

	/** On sign-out: clear memory (saved history stays in this browser under the user's key). */
	reset() {
		this.stop();
		this.ctl = undefined;
		this.busy = false;
		clearInterval(this.cooldownTimer);
		this.cooldown = 0;
		this.conversations = [];
		this.activeId = null;
		this.key = '';
	}

	/** On account deletion: also erase saved history. */
	purge() {
		try { if (this.key) localStorage.removeItem(this.key); } catch { /* ignore */ }
		this.reset();
	}
}

export const chat = new ChatStore();
