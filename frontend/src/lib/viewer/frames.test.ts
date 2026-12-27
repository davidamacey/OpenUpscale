import { describe, expect, it } from 'vitest';
import { frameIndex, frameTime, lastFrame, snap } from './frames';

const ntsc = 24000 / 1001;

describe('frames', () => {
  it('finds the same frame from its middle and from its start', () => {
    for (let i = 0; i < 2000; i++) {
      expect(frameIndex(frameTime(i, ntsc), ntsc)).toBe(i);
      expect(frameIndex(i / ntsc, ntsc)).toBe(i);
    }
  });

  it('stays inside the video', () => {
    expect(lastFrame(2, 25)).toBe(49);
    expect(snap(5, 2, 25)).toBeCloseTo(49.5 / 25);
    expect(snap(-1, 2, 25)).toBeCloseTo(0.5 / 25);
  });
});
