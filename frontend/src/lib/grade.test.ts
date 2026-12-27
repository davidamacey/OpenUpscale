import { describe, expect, it } from 'vitest';
import type { Agreement, Grade, Round } from './api/types';
import { gradeLabel, gradeNote, isPending, partLines, trustLine } from './grade';

const round = (values: object) =>
  ({ status: 'scored', grade_status: 'done', clips: [], ...values }) as unknown as Round;

describe('AI grade', () => {
  it('names the flags after the score, and never invents a score', () => {
    const grade: Grade = { score: 45, version: 'v0', flags: ['flicker'], parts: [] };
    expect(gradeLabel(grade)).toBe('AI grade 45, flicker');
    expect(gradeLabel({ ...grade, score: null, flags: [] })).toBe('No AI grade');
  });

  it('says that no face is not a pass, and that a part failed', () => {
    const part = { value: null, baseline: null };
    const lines = partLines({
      score: null,
      version: 'v0',
      flags: [],
      parts: [
        { ...part, name: 'blockiness', state: 'better' },
        { ...part, name: 'faces', state: 'not-applicable' },
        { ...part, name: 'halo', state: 'error' },
      ],
    });
    expect(lines).toEqual([
      'Blocks: fewer than plain resize',
      'Faces: none large enough',
      'Halos: could not be measured',
    ]);
  });

  it('waits for a grade only when the server says there is one to wait for', () => {
    expect(isPending(round({ status: 'rendering', grade_status: null }))).toBe(true);
    expect(isPending(round({ status: 'ready', grade_status: null }))).toBe(false);
    expect(isPending(round({ grade_status: 'running' }))).toBe(true);
    expect(isPending(round({}))).toBe(false);
  });

  it('mentions the hidden plain resize only when the round had none', () => {
    const clips = (engine: string) => [{ outputs: [{ engine }] }];
    expect(gradeNote(round({ clips: clips('span') }))).toContain('hidden');
    expect(gradeNote(round({ clips: clips('lanczos') }))).not.toContain('hidden');
    expect(gradeNote(round({ grade_status: 'off' }))).toBe('');
  });

  it('is experimental until the server trusts it', () => {
    const found = {
      source_kind: null,
      agreement: 0.61,
      pairs: 140,
      low: 0.52,
      high: 0.7,
      trusted: false,
    } as Agreement;
    expect(trustLine(found)).toBe(
      'Experimental: agreed with you on 61 percent of 140 pairs (likely between 52 and 70 percent).'
    );
    expect(trustLine({ ...found, trusted: true })).toContain('well enough to pre-screen');
    expect(trustLine({ ...found, source_kind: 'film', agreement: null }, 'Film')).toBe(
      'Film: Experimental: no graded held-out clips yet.'
    );
  });
});
