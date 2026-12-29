import { describe, expect, it } from 'vitest';
import { addClip, loadClips, MAX_CLIPS } from './basket';

const clip = (start_s: number) => ({ root: 'tv', path: 'a.mkv', start_s, seconds: 20 });

describe('round basket', () => {
  it('adds an excerpt once', () => {
    const one = addClip([], clip(0));
    expect(one).toEqual([clip(0)]);
    expect(addClip([clip(0)], clip(0))).toMatch(/already/);
    expect(addClip([clip(0)], clip(30))).toHaveLength(2);
  });

  it('stops at the contract limit', () => {
    const full = Array.from({ length: MAX_CLIPS }, (_, i) => clip(i));
    expect(addClip(full, clip(99))).toMatch(/at most 8/);
  });

  it('survives a broken stored value', () => {
    expect(loadClips({ getItem: () => '{nope' }, 'clips')).toEqual([]);
    expect(loadClips({ getItem: () => '{}' }, 'clips')).toEqual([]);
  });
});
