import DOMPurify from 'dompurify';
import { marked } from 'marked';

DOMPurify.addHook('afterSanitizeAttributes', (node) => {
	if (node.tagName === 'A') {
		node.setAttribute('target', '_blank');
		node.setAttribute('rel', 'noopener noreferrer');
	}
});

/** Advisor answers are markdown from an LLM: always sanitise before using {@html}. */
export function renderMarkdown(src: string): string {
	const html = marked.parse(src, { async: false, breaks: true }) as string;
	return DOMPurify.sanitize(html, { USE_PROFILES: { html: true }, ADD_ATTR: ['target'] });
}
