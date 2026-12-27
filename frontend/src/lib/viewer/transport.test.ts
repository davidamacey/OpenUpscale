import { describe, expect, it } from 'vitest';
import { Transport, type Media } from './transport';

class FakeMedia implements Media {
  currentTime = 0;
  duration = 20;
  paused = true;
  ended = false;
  seeking = false;
  readyState = 4;
  playbackRate = 1;
  muted = false;
  play() {
    this.paused = false;
    return Promise.resolve();
  }
  pause() {
    this.paused = true;
  }
}

function setup(count = 3) {
  const media = Array.from({ length: count }, () => new FakeMedia());
  const transport = new Transport(() => media);
  transport.fps = 25;
  return { media, transport };
}
const times = (media: FakeMedia[]) => media.map((m) => m.currentTime);

describe('Transport', () => {
  it('plays all together and lets only the first be heard', () => {
    const { media, transport } = setup();
    transport.play();
    expect(media.map((m) => [m.paused, m.muted])).toEqual([
      [false, false],
      [false, true],
      [false, true],
    ]);
  });

  it('seeks every video to the same frame', () => {
    const { media, transport } = setup();
    transport.seek(10.01);
    expect(times(media)).toEqual([10.02, 10.02, 10.02]);
  });

  it('pauses on one frame for all, whatever their drift', () => {
    const { media, transport } = setup();
    transport.play();
    media[0].currentTime = 3.005;
    media[1].currentTime = 3.09;
    transport.pause();
    expect(media.every((m) => m.paused)).toBe(true);
    expect(times(media)).toEqual([3.02, 3.02, 3.02]);
  });

  it('steps one frame at a time, both ways', () => {
    const { media, transport } = setup();
    transport.seek(1);
    transport.step(1);
    expect(times(media)[2]).toBeCloseTo(26.5 / 25);
    transport.step(-1);
    transport.step(-1);
    expect(times(media)[2]).toBeCloseTo(24.5 / 25);
  });

  it('holds everyone while one is loading', () => {
    const { media, transport } = setup();
    transport.play();
    media[2].readyState = 1;
    transport.tick();
    expect(media.every((m) => m.paused)).toBe(true);
    media[2].readyState = 4;
    transport.tick();
    expect(media.every((m) => !m.paused)).toBe(true);
  });

  it('nudges a little drift, jumps a large one and leaves the master alone', () => {
    const { media, transport } = setup();
    transport.play();
    media[0].currentTime = 5;
    media[1].currentTime = 5.1;
    media[2].currentTime = 4;
    transport.tick();
    expect(media[0].playbackRate).toBe(1);
    expect(media[1].playbackRate).toBeCloseTo(0.95);
    expect(media[2].currentTime).toBe(5);
  });

  it('loops all from the start, or stops on the last frame', () => {
    const { media, transport } = setup();
    transport.play();
    media.forEach((m) => (m.currentTime = 20));
    transport.tick();
    expect(times(media)).toEqual([0, 0, 0]);
    expect(transport.playing).toBe(true);

    transport.loop = false;
    media.forEach((m) => (m.currentTime = 20));
    transport.tick();
    expect(transport.playing).toBe(false);
    expect(times(media)[1]).toBeCloseTo(499.5 / 25);
  });

  it('loops when a follower ends first, which Firefox reports as nothing left to play', () => {
    const { media, transport } = setup();
    transport.play();
    media[0].currentTime = 19.95;
    Object.assign(media[1], { currentTime: 20, ended: true, paused: true, readyState: 2 });
    transport.tick();
    expect(times(media)).toEqual([0, 0, 0]);
    Object.assign(media[1], { ended: false, readyState: 4 });
    transport.tick();
    expect(media.every((m) => !m.paused)).toBe(true);
  });

  it('starts over when played from the end', () => {
    const { media, transport } = setup();
    media.forEach((m) => (m.currentTime = 19.98));
    transport.play();
    expect(times(media)).toEqual([0, 0, 0]);
  });
});
