import http from 'node:http';
import https from 'node:https';
import { handler } from './build/handler.js';

const chatPath = '/api/v1/advisor/chat';
const target = new URL(chatPath, process.env.BACKEND_URL || process.env.PUBLIC_API_URL || 'http://localhost:8000');
const server = http.createServer(handler);

server.on('upgrade', (request, client, head) => {
	if (request.url !== chatPath || request.headers.upgrade?.toLowerCase() !== 'websocket') {
		client.end('HTTP/1.1 404 Not Found\r\nConnection: close\r\n\r\n');
		return;
	}

	const transport = target.protocol === 'https:' ? https : http;
	const upstream = transport.request(target, { headers: request.headers });
	client.on('error', () => upstream.destroy());
	client.on('close', () => upstream.destroy());
	upstream.setTimeout(10000, () => upstream.destroy());
	upstream.on('error', () => client.destroy());
	upstream.on('response', (response) => {
		response.resume();
		client.end(`HTTP/1.1 ${response.statusCode} ${response.statusMessage}\r\nConnection: close\r\n\r\n`);
	});
	upstream.on('upgrade', (response, socket, pending) => {
		socket.setTimeout(0);
		socket.on('error', () => client.destroy());
		socket.on('close', () => client.destroy());
		client.on('close', () => socket.destroy());

		const headers = [];
		for (let i = 0; i < response.rawHeaders.length; i += 2) {
			headers.push(`${response.rawHeaders[i]}: ${response.rawHeaders[i + 1]}`);
		}
		client.write(`HTTP/1.1 101 Switching Protocols\r\n${headers.join('\r\n')}\r\n\r\n`);
		client.write(pending);
		socket.write(head);
		client.pipe(socket).pipe(client);
	});
	upstream.end();
});

server.listen(Number(process.env.PORT || 3000), process.env.HOST || '0.0.0.0');
