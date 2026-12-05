import { apiResponse } from './api';
import { API_BASE } from './config';

export interface SavedCV {
	id: string;
	filename: string;
	size_bytes: number;
	created_at: string;
	download_url: string;
}

export interface CVList {
	items: SavedCV[];
	upload_url: string;
	max_files: number;
	max_file_bytes: number;
}

export interface CVComparison {
	overall_score: number;
	missing: string[];
	changes: string[];
	suggestions: string[];
	skill_coverage?: boolean;
}

export async function uploadCv(uploadUrl: string, file: File): Promise<SavedCV> {
	const response = await apiResponse(`${API_BASE}${uploadUrl}`, {
		method: 'POST',
		headers: { 'X-CV-Filename': encodeURIComponent(file.name) },
		body: file.slice(0, file.size, 'application/pdf')
	});
	return response.json();
}

export async function fetchCvPdf(cv: SavedCV, signal?: AbortSignal): Promise<Blob> {
	const response = await apiResponse(`${API_BASE}${cv.download_url}`, { signal });
	return response.blob();
}
