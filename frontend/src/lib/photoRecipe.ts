import { defaultOf } from './choices';
import type { PhotoOptions, PhotoRecipe, PhotoSettings } from './api/types';

/** The API's own defaults; a test compares them with backend/openapi.json. */
export const WRITTEN: PhotoSettings = { format: 'same', quality: 95, clean: null, location: true };

export const firstRecipe = ({ scales, kinds, formats }: PhotoOptions): PhotoRecipe => ({
  scale: defaultOf(scales),
  kind: defaultOf(kinds),
  engine: null,
  settings: { ...WRITTEN, format: defaultOf(formats) },
});

/** Of a preset: only what a recipe has. */
export const recipeOf = ({ scale, kind, engine, settings }: PhotoRecipe): PhotoRecipe => ({
  scale,
  kind,
  engine,
  settings: { ...settings },
});

/** The model it is made with: the one that was chosen, or the best for its kind. */
export const engineOf = ({ engine, kind }: PhotoRecipe, options: PhotoOptions): string =>
  engine ?? options.kinds.find((choice) => choice.value === kind)?.engine ?? '';
