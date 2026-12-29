import { onDestroy } from 'svelte';
import { retryDelay } from '#lib/picture.js';

/** For one `<img>`: takes a picture that did not come away, and brings it back when the server was only busy. */
export class PictureTries {
  /** The address that did not load; not shown until it is tried again. */
  failed = $state<string | null>(null);
  #tries = 0;
  #timer: ReturnType<typeof setTimeout> | undefined;
  #gone = false;

  constructor() {
    onDestroy(() => {
      this.#gone = true;
      clearTimeout(this.#timer);
    });
  }

  async failedToLoad(url: string, giveUp?: () => void): Promise<void> {
    this.failed = url;
    this.#tries += 1;
    const delay = await retryDelay(url, this.#tries);
    if (this.#gone) return;
    if (delay !== null) {
      this.#timer = setTimeout(() => (this.failed = null), delay);
    } else if (giveUp) {
      // Whoever is told decides when to try again.
      this.failed = null;
      this.#tries = 0;
      giveUp();
    }
  }
}
