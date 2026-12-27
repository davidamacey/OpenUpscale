/** The excerpts picked on Videos, waiting to become a blind round. Kept across reloads. */
import type { ClipRequest } from './api/types';

/** The contract's limits; a test compares them with backend/openapi.json. */
export const MAX_CLIPS = 8;
export const MIN_ENGINES = 2;
export const MAX_ENGINES = 6;
export const MIN_SECONDS = 2;
export const MAX_SECONDS = 60;

const KEY = 'openupscale:clips';

export function loadClips(storage: Pick<Storage, 'getItem'>): ClipRequest[] {
  try {
    const value: unknown = JSON.parse(storage.getItem(KEY) ?? '[]');
    return Array.isArray(value) ? (value as ClipRequest[]).slice(0, MAX_CLIPS) : [];
  } catch {
    return [];
  }
}

export function saveClips(storage: Pick<Storage, 'setItem'>, clips: ClipRequest[]): void {
  storage.setItem(KEY, JSON.stringify(clips));
}

/** The list with the clip added; an error message when it cannot be. */
export function addClip(clips: ClipRequest[], clip: ClipRequest): ClipRequest[] | string {
  if (clips.length >= MAX_CLIPS) return `A round holds at most ${MAX_CLIPS} clips`;
  const same = (c: ClipRequest) =>
    c.root === clip.root &&
    c.path === clip.path &&
    c.start_s === clip.start_s &&
    c.seconds === clip.seconds;
  return clips.some(same) ? 'That excerpt is already in the round' : [...clips, clip];
}
