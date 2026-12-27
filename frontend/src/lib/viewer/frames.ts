/** Frame arithmetic for stepping. */

/** For rounds made before the server kept the frame rate. */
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
