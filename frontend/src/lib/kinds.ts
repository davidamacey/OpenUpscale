import { labelOf } from '#lib/choices.js';
import { optionsStore, photoOptionsStore } from '#lib/stores/options.svelte.js';
import type { AnyKind, Choice, Engine, Media } from '#lib/api/types.js';

export const kindsOf = (media: Media): Choice<AnyKind>[] =>
  media === 'photo' ? (photoOptionsStore.data?.kinds ?? []) : optionsStore.all.source_kinds;

/** In words; no kind is of both videos and photos. */
export const kindLabel = (kind: AnyKind): string =>
  labelOf([...kindsOf('video'), ...kindsOf('photo')], kind);

/** The models that enlarge a video, or a photo. */
export const enlarging = (engines: Engine[], media: Media): Engine[] =>
  engines.filter((engine) => engine.media.includes(media) && engine.step === 'upscale');
