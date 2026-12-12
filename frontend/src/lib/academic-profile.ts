import type { AcademicProfile, ClusterName, Faculty, University } from './types';

export interface AcademicSelection {
	university: University | '';
	universityName: string;
	faculty: Faculty | '';
	year: string;
	term: string;
	target: ClusterName | '';
}

export function academicSelection(profile?: AcademicProfile | null): AcademicSelection {
	const [year, term] = (profile?.current_semester ?? '').split('.');
	return {
		university: profile?.university ?? '',
		universityName: profile?.university_name ?? '',
		faculty: profile?.faculty ?? '',
		year: year ?? '',
		term: term ?? '',
		target: profile?.target_cluster ?? ''
	};
}

export function academicPayload(selection: AcademicSelection): AcademicProfile {
	const vavuniya = selection.university === 'vavuniya';
	const technology = vavuniya && selection.faculty === 'technological_studies';
	return {
		university: selection.university || null,
		university_name: selection.university === 'other' ? selection.universityName.trim() : null,
		faculty: vavuniya ? selection.faculty || null : null,
		current_semester: technology && selection.year && selection.term ? `${selection.year}.${selection.term}` : null,
		target_cluster: selection.target || null
	};
}
