export const CATEGORIES = ['Software Engineering', 'DevOps/Cloud', 'Cybersecurity', 'Networking', 'Data/AI'] as const;
// The API can still return existing discussions in this category.
export type Category = (typeof CATEGORIES)[number] | 'Systems/Low-Level';
export type Sort = 'latest' | 'popular' | 'unanswered';

export interface Topic {
	id: string;
	title: string;
	body: string;
	category: Category;
	author: string;
	createdAt: number; // epoch ms
	lastActivityAt: number;
	replyCount: number;
}
export interface Reply {
	id: string;
	topicId: string;
	author: string;
	body: string;
	createdAt: number;
}
export interface TopicQuery { category?: Category | ''; search?: string; sort: Sort; limit: number; offset: number }
export interface TopicPage { items: Topic[]; total: number }
export interface NewTopic { title: string; body: string; category: Category }

export interface CommunityApi {
	listTopics(query: TopicQuery, signal?: AbortSignal): Promise<TopicPage>;
	getTopic(id: string, signal?: AbortSignal): Promise<{ topic: Topic; replies: Reply[] }>;
	createTopic(input: NewTopic): Promise<Topic>;
	addReply(topicId: string, body: string): Promise<Reply>;
	deleteTopic(id: string): Promise<void>;
	deleteReply(id: string): Promise<void>;
}

export const LIMITS = { search: 100, offset: 1_000_000, title: 150, body: 5000, reply: 3000 } as const;
