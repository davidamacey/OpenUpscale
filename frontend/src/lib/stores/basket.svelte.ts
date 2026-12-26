import { addClip, loadClips, saveClips } from '#lib/basket.js';
import type { ClipRequest } from '#lib/api/types.js';

class BasketStore {
  clips = $state<ClipRequest[]>(loadClips(localStorage));

  #set(clips: ClipRequest[]): void {
    this.clips = clips;
    saveClips(localStorage, $state.snapshot(clips));
  }

  /** An error message when the clip could not be added. */
  add(clip: ClipRequest): string | null {
    const next = addClip(this.clips, clip);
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

export const basket = new BasketStore();
