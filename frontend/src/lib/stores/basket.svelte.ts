import { addClip, loadClips, saveClips } from '#lib/basket.js';
import type { ClipRequest, PhotoClipRequest } from '#lib/api/types.js';

class BasketStore<C> {
  readonly #key: string;
  clips = $state<C[]>([]);

  constructor(key: string) {
    this.#key = key;
    this.clips = loadClips<C>(localStorage, key);
  }

  #set(clips: C[]): void {
    this.clips = clips;
    saveClips(localStorage, this.#key, $state.snapshot(clips));
  }

  /** An error message when the clip could not be added. */
  add(clip: C): string | null {
    const next = addClip($state.snapshot(this.clips) as C[], clip);
    if (typeof next === 'string') return next;
    this.#set(next);
    return null;
  }

  remove(index: number): void {
    this.#set(this.clips.filter((_, i) => i !== index));
  }

  clear(): void {
    this.#set([]);
  }
}

export const basket = new BasketStore<ClipRequest>('openupscale:clips');
export const photoBasket = new BasketStore<PhotoClipRequest>('openupscale:photo-areas');
