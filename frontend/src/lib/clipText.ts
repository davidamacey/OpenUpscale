import type { Clip } from './api/types';
import { formatTime } from './format';

/** Which part of which file a clip or a preview shows. */
export function clipText({
  source,
  area,
  start_s,
  seconds,
}: Pick<Clip, 'source' | 'area' | 'start_s' | 'seconds'>): string {
  return area
    ? `${source}, ${area.w} x ${area.h} pixels at ${area.x}, ${area.y}`
    : seconds === null
      ? source
      : `${source}, from ${formatTime(start_s ?? 0)} for ${seconds} s`;
}
