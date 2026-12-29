/** The scores of a round while they are being judged. Outputs are known by ID and label only. */
import type { Output, Round, Scores } from './api/types';

interface Mark {
  rank: number | null;
  severe: boolean;
  /** Asked of photos only: null until it is answered. */
  same_picture?: boolean | null;
  note: string;
}
export type Draft = Record<string, Mark>;

const outputsOf = (round: Round): Output[] => round.clips.flatMap((c) => c.outputs);

/** A mark for every output of the round, filled from `saved` where it has one. */
export function draftFor(round: Round, saved: Partial<Draft> = {}): Draft {
  return Object.fromEntries(
    outputsOf(round).map((o) => [o.id, { rank: null, severe: false, note: '', ...saved[o.id] }])
  );
}

const asksSame = (round: Round) => round.media === 'photo';

/** How many outputs lack a rank, or the answer whether a photo is still the same picture. */
export const unmarked = (round: Round, draft: Draft): number =>
  outputsOf(round).filter(
    ({ id }) => !draft[id]?.rank || (asksSame(round) && typeof draft[id].same_picture !== 'boolean')
  ).length;

/** The request body: every output of the round exactly once. Ties keep their shared number. */
export function toScores(round: Round, draft: Draft): Scores {
  return {
    scores: outputsOf(round).map((o) => {
      const mark = draft[o.id];
      if (!mark?.rank) throw new Error('Every output needs a rank');
      return {
        output_id: o.id,
        rank: mark.rank,
        severe: mark.severe,
        note: mark.note.trim(),
        ...(asksSame(round) && { same_picture: mark.same_picture }),
      };
    }),
  };
}

const key = (roundId: string) => `openupscale:draft:${roundId}`;

export function loadDraft(storage: Pick<Storage, 'getItem'>, round: Round): Draft {
  try {
    return draftFor(round, JSON.parse(storage.getItem(key(round.id)) ?? '{}') as Draft);
  } catch {
    return draftFor(round);
  }
}

export function saveDraft(storage: Pick<Storage, 'setItem'>, roundId: string, draft: Draft): void {
  storage.setItem(key(roundId), JSON.stringify(draft));
}

export const dropDraft = (storage: Pick<Storage, 'removeItem'>, roundId: string): void =>
  storage.removeItem(key(roundId));
