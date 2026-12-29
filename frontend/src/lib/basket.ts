/** What was picked for a blind round: excerpts of videos, or areas of photos. Kept across reloads. */

/** The contract's limits; a test compares them with backend/openapi.json. */
export const MAX_CLIPS = 8;
export const MIN_ENGINES = 2;
export const MAX_ENGINES = 6;
export const MIN_SECONDS = 2;
export const MAX_SECONDS = 60;

type Stored = Pick<Storage, 'getItem'>;

export function loadClips<C>(storage: Stored, key: string): C[] {
  try {
    const value: unknown = JSON.parse(storage.getItem(key) ?? '[]');
    return Array.isArray(value) ? (value as C[]).slice(0, MAX_CLIPS) : [];
  } catch {
    return [];
  }
}

export function saveClips(storage: Pick<Storage, 'setItem'>, key: string, clips: unknown[]): void {
  storage.setItem(key, JSON.stringify(clips));
}

/** The list with the clip added; an error message when it cannot be. */
export function addClip<C>(clips: C[], clip: C): C[] | string {
  if (clips.length >= MAX_CLIPS) return `A round holds at most ${MAX_CLIPS} clips`;
  const same = (other: C) => JSON.stringify(other) === JSON.stringify(clip);
  return clips.some(same) ? 'That is already in the round' : [...clips, clip];
}
