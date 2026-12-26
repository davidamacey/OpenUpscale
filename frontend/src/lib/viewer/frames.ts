/** Frame arithmetic for stepping, and the frame rate read off a playing video. */

export const FRAME_RATES = [24000 / 1001, 24, 25, 30000 / 1001, 30, 50, 60000 / 1001, 60];
export const DEFAULT_FPS = 30000 / 1001;

/** Floating point leaves a time a hair short of its frame's start. */
const SLACK = 1e-3;

export const frameIndex = (time: number, fps: number) => Math.floor(time * fps + SLACK);

/** The middle of a frame, so that a seek cannot round into its neighbour. */
export const frameTime = (index: number, fps: number) => (index + 0.5) / fps;

export const lastFrame = (duration: number, fps: number) =>
  Math.max(0, Math.ceil(duration * fps - SLACK) - 1);

/** The middle of the frame at `time`, kept inside the video. */
export function snap(time: number, duration: number, fps: number): number {
  const index = Math.min(Math.max(frameIndex(time, fps), 0), lastFrame(duration, fps));
  return frameTime(index, fps);
}

/** The frame rate behind the media times of presented frames; null until there are enough. */
export function detectFps(mediaTimes: number[]): number | null {
  const gaps = mediaTimes
    .slice(1)
    .map((t, i) => t - mediaTimes[i])
    .filter((gap) => gap > 0 && gap < 0.1)
    .sort((a, b) => a - b);
  if (gaps.length < 8) return null;
  // The lower middle: a dropped frame doubles a gap but nothing halves one.
  const rate = 1 / gaps[Math.floor((gaps.length - 1) / 2)];
  const nearest = FRAME_RATES.reduce((a, b) => (Math.abs(b - rate) < Math.abs(a - rate) ? b : a));
  return Math.abs(nearest - rate) / nearest < 0.02 ? nearest : rate;
}
