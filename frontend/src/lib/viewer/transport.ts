/**
 * One transport for several videos of the same excerpt. The first is the master: its clock is the
 * clock, it alone is heard, and its speed is never changed. The others follow it.
 */
import { DEFAULT_FPS, frameIndex, frameTime, snap } from './frames';

/** What the transport needs of an HTMLVideoElement. */
export interface Media {
  currentTime: number;
  readonly duration: number;
  readonly paused: boolean;
  readonly ended: boolean;
  readonly seeking: boolean;
  readonly readyState: number;
  playbackRate: number;
  muted: boolean;
  play(): Promise<void>;
  pause(): void;
}

/** HTMLMediaElement.HAVE_FUTURE_DATA */
const CAN_PLAY = 3;
/** Seconds of drift past which a follower is moved instead of sped up or slowed. */
const JUMP = 0.25;
const NUDGE = 0.05;

export class Transport {
  playing = false;
  loop = true;
  muted = false;
  fps = DEFAULT_FPS;

  #media: () => Media[];

  constructor(media: () => Media[]) {
    this.#media = media;
  }

  get time(): number {
    return this.#media()[0]?.currentTime ?? 0;
  }

  /** The shortest of the videos whose length is known. */
  get duration(): number {
    const known = this.#media()
      .map((m) => m.duration)
      .filter((d) => Number.isFinite(d) && d > 0);
    return known.length ? Math.min(...known) : 0;
  }

  play(): void {
    if (this.duration && this.time >= this.duration - 1 / this.fps) this.#move(0);
    this.playing = true;
    // Straight away, while the browser still counts this as the user's own action.
    this.tick();
  }

  pause(): void {
    this.playing = false;
    this.#media().forEach((m) => m.pause());
    this.seek(this.time);
  }

  toggle(): void {
    if (this.playing) this.pause();
    else this.play();
  }

  /** Every video to the same frame. */
  seek(time: number): void {
    if (this.duration) this.#move(snap(time, this.duration, this.fps));
  }

  step(frames: number): void {
    this.playing = false;
    this.#media().forEach((m) => m.pause());
    this.seek(frameTime(frameIndex(this.time, this.fps) + frames, this.fps));
  }

  /** Call once per animation frame. */
  tick(): void {
    const media = this.#media();
    const [master, ...followers] = media;
    if (!master) return;
    media.forEach((m, i) => (m.muted = i > 0 || this.muted));
    if (!this.playing) return;

    const end = this.duration;
    // A follower may run a little ahead and end first. Firefox then reports it as short of data.
    if (media.some((m) => m.ended) || (end && master.currentTime >= end - 0.5 / this.fps)) {
      if (this.loop) this.#move(0);
      else {
        this.pause();
        return;
      }
    }
    // Nobody runs ahead while one is still loading or seeking.
    if (media.some((m) => m.seeking || m.readyState < CAN_PLAY)) {
      media.forEach((m) => m.pause());
      return;
    }
    master.playbackRate = 1;
    for (const follower of followers) this.#follow(follower, master.currentTime);
    media.filter((m) => m.paused).forEach((m) => this.#start(m));
  }

  #follow(follower: Media, time: number): void {
    const drift = follower.currentTime - time;
    if (Math.abs(drift) > JUMP) follower.currentTime = time;
    else if (Math.abs(drift) > 0.5 / this.fps) follower.playbackRate = 1 - Math.sign(drift) * NUDGE;
    else follower.playbackRate = 1;
  }

  #start(media: Media): void {
    media.play().catch((err: unknown) => {
      // A pause that overtakes a play is normal; a refusal to play at all is not.
      if (err instanceof Error && err.name === 'NotAllowedError') this.playing = false;
    });
  }

  #move(time: number): void {
    this.#media().forEach((m) => (m.currentTime = time));
  }
}
