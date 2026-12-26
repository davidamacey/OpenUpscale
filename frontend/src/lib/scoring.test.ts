import { describe, expect, it } from 'vitest';
import type { Round } from './api/types';
import { draftFor, loadDraft, toScores, unranked } from './scoring';

const round = {
  id: 'r1',
  clips: [
    { id: 'c1', outputs: [{ id: 'a' }, { id: 'b' }] },
    { id: 'c2', outputs: [{ id: 'c' }, { id: 'd' }] },
  ],
} as Round;

describe('scoring', () => {
  it('will not send a round with an output left out', () => {
    const draft = draftFor(round, { a: { rank: 1, severe: false, note: '' } });
    expect(unranked(round, draft)).toBe(3);
    expect(() => toScores(round, draft)).toThrow(/rank/);
  });

  it('sends every output once, with ties, flags and trimmed notes', () => {
    const draft = draftFor(round);
    for (const mark of Object.values(draft)) mark.rank = 1;
    draft.b = { rank: 1, severe: true, note: ' halo ' };
    const { scores } = toScores(round, draft);
    expect(scores.map((s) => s.output_id)).toEqual(['a', 'b', 'c', 'd']);
    expect(scores[1]).toEqual({ output_id: 'b', rank: 1, severe: true, note: 'halo' });
  });

  it('restores a saved draft and drops outputs the round does not have', () => {
    const stored = JSON.stringify({ a: { rank: 2 }, gone: { rank: 1 } });
    const draft = loadDraft({ getItem: () => stored }, round);
    expect(draft.a).toEqual({ rank: 2, severe: false, note: '' });
    expect(Object.keys(draft)).toEqual(['a', 'b', 'c', 'd']);
  });
});
