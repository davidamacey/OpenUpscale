import { parseTime } from './format';

/** A part of a video, as it is typed in: a start as text, and a length within limits. */
export class Excerpt {
  start = $state('0:00');
  seconds = $state(0);
  readonly duration: number;
  readonly min: number;
  readonly max: number;
  readonly startS = $derived(parseTime(this.start));
  /** The longest that fits after the start; 0 when the start is not a time. */
  readonly most = $derived.by(() =>
    this.startS === null ? 0 : Math.min(this.max, Math.floor(this.duration - this.startS))
  );
  readonly inside = $derived.by(() => this.most >= this.min);
  readonly valid = $derived.by(
    () => this.inside && this.seconds >= this.min && this.seconds <= this.most
  );

  constructor(
    limits: { duration: number; min: number; max: number },
    start: string,
    seconds: number
  ) {
    this.duration = limits.duration;
    this.min = limits.min;
    this.max = limits.max;
    this.start = start;
    this.seconds = seconds;
  }
}
