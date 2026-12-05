import { ApiError } from './errors';

export interface Resource<T> {
	readonly data: T | undefined;
	readonly error: ApiError | null;
	readonly loading: boolean;
	reload: () => void;
}

/**
 * Reactive data loader for use inside components. Anything reactive read synchronously by `fetcher`
 * (filters, page, ...) re-triggers the load, and the previous request is aborted.
 * Return `undefined` from `fetcher` to stay idle (e.g. required input missing).
 * Previous data stays visible while a new request is in flight.
 */
export function resource<T>(fetcher: (signal: AbortSignal) => Promise<T> | undefined): Resource<T> {
	const s = $state({ data: undefined as T | undefined, error: null as ApiError | null, loading: false, tick: 0 });

	$effect(() => {
		void s.tick;
		const ctl = new AbortController();
		const p = fetcher(ctl.signal);
		if (!p) {
			s.data = undefined;
			s.error = null;
			s.loading = false;
			return;
		}
		s.loading = true;
		p.then((d) => {
			if (ctl.signal.aborted) return;
			s.data = d;
			s.error = null;
			s.loading = false;
		}).catch((e) => {
			if (ctl.signal.aborted) return;
			s.error = e instanceof ApiError ? e : new ApiError(0, 'network_error', e?.message ?? 'Network error');
			s.loading = false;
		});
		return () => ctl.abort();
	});

	return {
		get data() { return s.data; },
		get error() { return s.error; },
		get loading() { return s.loading; },
		reload() { s.tick++; }
	};
}
