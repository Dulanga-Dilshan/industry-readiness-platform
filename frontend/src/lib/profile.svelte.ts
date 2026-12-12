import { api } from './api';
import type { Profile } from './types';

class ProfileStore {
	data = $state<Profile | null>(null);
	private loadedFor: string | null = null;
	private pending: Promise<void> | null = null;
	private revision = 0;

	/** Load once per signed-in user (safe to call repeatedly). */
	async ensure(userId: string) {
		if (this.loadedFor !== userId) {
			this.reset();
			this.loadedFor = userId;
			this.pending = this.load(this.revision);
		}
		await this.pending;
	}

	private async load(revision: number) {
		try {
			const profile = await api<Profile>('/me/profile');
			if (this.revision === revision) this.data = profile;
		} catch {
			// Non-fatal: the app works without personalisation.
		} finally {
			if (this.revision === revision) this.pending = null;
		}
	}

	async save(p: Profile) {
		const revision = this.revision;
		const profile = await api<Profile>('/me/profile', { method: 'PUT', body: p });
		if (revision === this.revision) {
			this.revision++;
			this.pending = null;
			this.data = profile;
		}
		return profile;
	}

	reset() {
		this.revision++;
		this.data = null;
		this.loadedFor = null;
		this.pending = null;
	}
}

export const profileStore = new ProfileStore();
