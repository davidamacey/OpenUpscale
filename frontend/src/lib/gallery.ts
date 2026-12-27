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
