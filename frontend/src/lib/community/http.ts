import { api } from '$lib/api';
import type { CommunityApi, Reply, Topic, TopicPage } from './types';

export const httpCommunity: CommunityApi = {
	listTopics: ({ category, search, sort, limit, offset }, signal) =>
		api<TopicPage>('/community/topics', { query: { category, q: search, sort, limit, offset }, anonymous: true, signal }),
	getTopic: (id, signal) =>
		api<{ topic: Topic; replies: Reply[] }>(`/community/topics/${encodeURIComponent(id)}`, { anonymous: true, signal }),
	createTopic: (input) => api<Topic>('/community/topics', { body: input }),
	addReply: (topicId, body) => api<Reply>(`/community/topics/${encodeURIComponent(topicId)}/replies`, { body: { body } }),
	deleteTopic: (id) => api<void>(`/admin/community/topics/${encodeURIComponent(id)}`, { method: 'DELETE' }),
	deleteReply: (id) => api<void>(`/admin/community/replies/${encodeURIComponent(id)}`, { method: 'DELETE' })
};
