import { formatBytes } from './format';
import type { MediaEntry, MediaHit } from './api/types';

/** The second line of a card. A search result also says what it belongs to and how good it is. */
export function cardLine(entry: MediaEntry | MediaHit): string {
  if (!('height' in entry)) {
    return entry.subtitle ?? (entry.is_dir ? 'Folder' : formatBytes(entry.size_bytes));
  }
  const quality = [entry.height && `${entry.height}p`, entry.upscaled && 'upscaled'];
  return [entry.subtitle, ...quality, entry.show].filter(Boolean).join(', ');
}

/** How the video browser shows a folder. The choice is kept across reloads. */
export type MediaView = 'grid' | 'list';

const KEY = 'openupscale:media-view';

export function loadView(storage: Pick<Storage, 'getItem'>): MediaView {
  try {
    return storage.getItem(KEY) === 'list' ? 'list' : 'grid';
  } catch {
    return 'grid';
  }
}

export function saveView(storage: Pick<Storage, 'setItem'>, view: MediaView): void {
  try {
    storage.setItem(KEY, view);
  } catch {
    // A full or blocked storage only loses the choice.
  }
}
