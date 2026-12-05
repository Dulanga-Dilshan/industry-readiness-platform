import { env } from '$env/dynamic/public';

/**
 * Where the BROWSER sends API calls.
 *  - empty (default): same-origin `/api/v1/*`, which this app proxies to BACKEND_URL (no CORS needed)
 *  - PUBLIC_API_URL=http://localhost:8000: the browser calls the backend directly (backend CORS_ORIGINS must allow this origin)
 */
export const API_BASE = (env.PUBLIC_API_URL ?? '').replace(/\/$/, '');
export const apiUrl = (path: string) => `${API_BASE}/api/v1${path}`;
