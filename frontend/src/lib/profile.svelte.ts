import { api } from './api';
import type { Profile } from './types';

class ProfileStore {
	data = $state<Profile | null>(null);
	private loadedFor: string | null = null;

	/** Load once per signed-in user (safe to call repeatedly). */
	async ensure(userId: string) {
		if (this.loadedFor === userId) return;
		this.loadedFor = userId;
		await this.load();
	}

	async load() {
		try {
			this.data = await api<Profile>('/me/profile');
		} catch {
			// Non-fatal: the app works without personalisation.
		}
	}

	async save(p: Profile) {
		this.data = await api<Profile>('/me/profile', { method: 'PUT', body: p });
		return this.data;
	}

	reset() {
		this.data = null;
		this.loadedFor = null;
	}
}

export const profileStore = new ProfileStore();
