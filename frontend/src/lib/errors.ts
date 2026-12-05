export class ApiError extends Error {
	constructor(
		public status: number,
		public code: string,
		message: string,
		public retryAfter?: number
	) {
		super(message);
		this.name = 'ApiError';
	}

	static async fromResponse(res: Response): Promise<ApiError> {
		const body = await res.json().catch(() => ({}) as Record<string, unknown>);
		const retry = Number(res.headers.get('retry-after'));
		return new ApiError(
			res.status,
			typeof body.code === 'string' ? body.code : 'bad_response',
			typeof body.message === 'string' ? body.message : res.statusText || 'Request failed',
			Number.isFinite(retry) && retry > 0 ? retry : undefined
		);
	}
}

/** The backend refused because the visitor is not logged in (public pages show a "log in" state instead of failing). */
export const needsLogin = (e: unknown) => e instanceof ApiError && (e.status === 401 || e.status === 403);
