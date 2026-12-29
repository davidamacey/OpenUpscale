/** What jsdom lacks of a browser: modal dialogs, popovers, media queries and playing videos. */
import '@testing-library/jest-dom/vitest';
import { afterEach, beforeEach } from 'vitest';
import { optionsStore, photoOptionsStore } from '#lib/stores/options.svelte.js';
import { photoWork } from '#lib/stores/photoWork.svelte.js';
import { OPTIONS, resetServer } from './server';

export const screenSize = { width: 1280 };

interface Playback {
  currentTime: number;
  paused: boolean;
}
const playbacks = new WeakMap<HTMLMediaElement, Playback>();
function playback(media: HTMLMediaElement): Playback {
  const known = playbacks.get(media) ?? { currentTime: 0, paused: true };
  playbacks.set(media, known);
  return known;
}

Object.defineProperties(HTMLMediaElement.prototype, {
  currentTime: {
    get(this: HTMLMediaElement) {
      return playback(this).currentTime;
    },
    set(this: HTMLMediaElement, time: number) {
      playback(this).currentTime = time;
    },
  },
  paused: {
    get(this: HTMLMediaElement) {
      return playback(this).paused;
    },
  },
  duration: { get: () => 20 },
  readyState: { get: () => 4 },
  play: {
    async value(this: HTMLMediaElement) {
      playback(this).paused = false;
    },
  },
  pause: {
    value(this: HTMLMediaElement) {
      playback(this).paused = true;
    },
  },
});

HTMLDialogElement.prototype.showModal = function () {
  this.open = true;
};
HTMLDialogElement.prototype.close = function () {
  this.open = false;
};
HTMLElement.prototype.showPopover = () => undefined;
HTMLElement.prototype.hidePopover = () => undefined;

/** Knows `min-width` in rem only, which is all the app asks. */
window.matchMedia = (query) => {
  const rem = Number(/min-width: ([\d.]+)rem/.exec(query)?.[1]);
  if (!rem) throw new Error(`no stand-in for the media query ${query}`);
  const list = new EventTarget() as MediaQueryList;
  return Object.assign(list, { media: query, matches: screenSize.width >= rem * 16 });
};

beforeEach(() => {
  resetServer();
  localStorage.clear();
  optionsStore.data = OPTIONS;
  photoOptionsStore.data = null;
  photoWork.reset();
});
afterEach(() => {
  localStorage.clear();
  screenSize.width = 1280;
});
window.scrollTo = () => undefined;
