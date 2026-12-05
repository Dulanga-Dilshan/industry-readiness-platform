import { sveltekit } from '@sveltejs/kit/vite';
import { defineConfig, loadEnv } from 'vite';

export default defineConfig(({ mode }) => {
	const env = loadEnv(mode, process.cwd(), '');
	const proxy = {
		'/api/v1/advisor/chat': {
			target: env.BACKEND_URL || env.PUBLIC_API_URL || 'http://localhost:8000',
			ws: true
		}
	};
	return { plugins: [sveltekit()], server: { port: 5173, proxy }, preview: { proxy } };
});
