import { apiUrl } from './config';
import { auth } from './auth.svelte';
import { ApiError } from './errors';

interface StreamHandlers {
	onSession?: (id: string) => void;
	onEvent: (event: string, data: Record<string, unknown>) => void;
}

/** Send one question over a socket. Closing it cancels the upstream response. */
async function exchange(token: string, question: string, sessionId: string | null, h: StreamHandlers, signal: AbortSignal) {
	signal.throwIfAborted();
	const url = new URL(apiUrl('/advisor/chat'), location.origin);
	url.protocol = url.protocol === 'https:' ? 'wss:' : 'ws:';
	const socket = new WebSocket(url);
	return new Promise<void>((resolve, reject) => {
		let terminal = false;
		const cleanup = () => signal.removeEventListener('abort', abort);
		const fail = (error: unknown) => {
			cleanup();
			socket.close();
			reject(error);
		};
		const abort = () => fail(signal.reason);
		signal.addEventListener('abort', abort, { once: true });
		socket.onopen = () => socket.send(JSON.stringify({ token, question, session_id: sessionId }));
		socket.onmessage = ({ data: raw }) => {
			try {
				const { event, data } = JSON.parse(raw);
				if (event === 'request_error') {
					fail(new ApiError(data.status, data.code, data.message, data.retry_after || undefined));
				} else if (event === 'session') {
					h.onSession?.(data.id);
				} else {
					terminal ||= event === 'done' || event === 'error';
					h.onEvent(event, data);
				}
			} catch (error) {
				fail(error);
			}
		};
		socket.onclose = (event) => {
			cleanup();
			if (terminal && event.wasClean) resolve();
			else reject(new Error('Advisor connection closed before the response finished'));
		};
	});
}

export async function streamAsk(question: string, sessionId: string | null, h: StreamHandlers, signal: AbortSignal) {
	const token = await auth.getToken();
	if (!token) {
		signal.throwIfAborted();
		auth.expire(location.pathname + location.search);
		throw new ApiError(401, 'not_authenticated', 'Log in to chat with the advisor.');
	}
	try {
		await exchange(token, question, sessionId, h, signal);
	} catch (error) {
		if (!(error instanceof ApiError) || error.status !== 401) throw error;
		signal.throwIfAborted();
		if (await auth.refresh() && auth.token) {
			await exchange(auth.token, question, sessionId, h, signal);
			return;
		}
		signal.throwIfAborted();
		auth.expire(location.pathname + location.search);
		throw error;
	}
}
