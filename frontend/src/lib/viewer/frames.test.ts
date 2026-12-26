import { describe, expect, it } from 'vitest';
import { detectFps, frameIndex, frameTime, lastFrame, snap } from './frames';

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

  it('reads the frame rate despite dropped frames', () => {
    const times = [0, 1, 2, 3, 5, 6, 7, 9, 10, 11, 12, 13].map((i) => i / ntsc);
    expect(detectFps(times)).toBe(ntsc);
    expect(detectFps(times.slice(0, 4))).toBeNull();
  });
});
