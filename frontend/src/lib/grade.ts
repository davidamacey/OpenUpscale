/** The AI grade in plain words. Every comparison is with a plain resize of the same clip. */
import type { Agreement, Grade, GradeFlag, GradeMetric, GradeState, Round } from './api/types';

const FLAGS: Record<GradeFlag, string> = {
  halo: 'halos',
  drift: 'picture changed',
  invented: 'invented detail',
  face: 'face changed',
  lettering: 'lettering changed',
  flicker: 'flicker',
};

type Words = Partial<Record<GradeState, string>>;

/** A guard only says whether it was tripped, so it has no "better". */
const PARTS: Record<GradeMetric, [string, Words]> = {
  blockiness: [
    'Blocks',
    { better: 'fewer than plain resize', same: 'as many as plain resize', worse: 'more' },
  ],
  sharpness: ['Edges', { better: 'crisper than plain resize', same: 'as soft', worse: 'softer' }],
  arniqa: [
    'Picture defects',
    { better: 'fewer than plain resize', same: 'as many as plain resize', worse: 'more' },
  ],
  uvq: [
    'Video quality model',
    {
      better: 'prefers it to plain resize',
      same: 'sees no difference',
      worse: 'prefers plain resize',
    },
  ],
  halo: ['Halos', { same: 'none found', worse: 'bright or dark lines along edges' }],
  source_match: ['Match with the source', { same: 'kept', worse: 'the picture drifted' }],
  embedding_match: ['Content', { same: 'kept', worse: 'something looks different or invented' }],
  faces: [
    'Faces',
    { same: 'kept', worse: 'may be another person', 'not-applicable': 'none large enough' },
  ],
  lettering: [
    'Lettering',
    { same: 'kept', worse: 'reads differently', 'not-applicable': 'no steady text found' },
  ],
  flicker: [
    'Flicker',
    { same: 'none found', worse: 'shimmers', 'not-applicable': 'no scene long enough' },
  ],
};

/** For example "AI grade 45, flicker". */
export function gradeLabel(grade: Grade): string {
  const score = grade.score === null ? 'No AI grade' : `AI grade ${grade.score}`;
  return [score, ...grade.flags.map((flag) => FLAGS[flag])].join(', ');
}

export function partLines(grade: Grade): string[] {
  return grade.parts.map(({ name, state }) => {
    const [title, words] = PARTS[name];
    return `${title}: ${words[state] ?? 'could not be measured'}`;
  });
}

/** The page has something to wait for: a render, an original, or a grade the owner may already see. */
export const isPending = (round: Round | null): boolean =>
  round?.status === 'rendering' ||
  round?.grade_status === 'queued' ||
  round?.grade_status === 'running' ||
  (!!round &&
    ['ready', 'scored'].includes(round.status) &&
    round.clips.some((clip) => clip.original.status === 'queued'));

/** Everything about a round that changes by itself. */
export const progress = (round: Round): string =>
  [round.status, round.grade_status, ...round.clips.map((clip) => clip.original.status)].join();

const PLAIN_RESIZE = 'lanczos';

/** One line under a scored round, or nothing when grading was off. */
export function gradeNote(round: Round): string {
  switch (round.grade_status) {
    case 'queued':
    case 'running':
      return 'The AI grade is being worked out. It appears here by itself.';
    case 'failed':
      return 'There is no AI grade: the grader failed. The reason is in the worker log.';
    case 'done': {
      const hidden = !round.clips.some((c) => c.outputs.some((o) => o.engine === PLAIN_RESIZE));
      const note = 'AI grade: plain resize = 50. Experimental, your ranking decides.';
      return hidden ? `${note} A hidden plain resize was made to compare with.` : note;
    }
    default:
      return '';
  }
}

const percent = (share: number) => `${Math.round(share * 100)} percent`;

/** `kind` names the kind of source it is about; empty for all of them together. */
export function trustLine(a: Agreement, kind = ''): string {
  const who = kind ? `${kind}: ` : '';
  if (a.agreement === null) return `${who}Experimental: no graded held-out clips yet.`;
  const range =
    a.low !== null && a.high !== null
      ? ` (likely between ${Math.round(a.low * 100)} and ${percent(a.high)})`
      : '';
  const agreed = `agreed with you on ${percent(a.agreement)} of ${a.pairs} ${a.pairs === 1 ? 'pair' : 'pairs'}${range}`;
  return a.trusted
    ? `${who}Agrees with you well enough to pre-screen new models: ${agreed}.`
    : `${who}Experimental: ${agreed}.`;
}
