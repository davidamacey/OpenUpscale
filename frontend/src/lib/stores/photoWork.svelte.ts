import { firstRecipe, recipeOf } from '#lib/photoRecipe.js';
import { MIDDLE, type Point } from '#lib/photoArea.js';
import type { MediaEntry, PhotoOptions, PhotoPreset, PhotoRecipe } from '#lib/api/types.js';

/** A photo, or a folder for every photo below it. */
export interface Picked {
  root: string;
  entry: MediaEntry;
}

const same = (a: Picked, b: Picked) => a.root === b.root && a.entry.path === b.entry.path;
const holds = (folder: Picked, root: string, path: string) =>
  folder.entry.is_dir &&
  folder.root === root &&
  (folder.entry.path === '' ||
    path === folder.entry.path ||
    path.startsWith(`${folder.entry.path}/`));

/** What is being prepared on Photos. It outlives the page, so that a preview leads back to the same choice. */
class PhotoWork {
  root = $state('');
  path = $state('');
  chosen = $state.raw<Picked[]>([]);
  /** The photo that the options and the preview are shown for. */
  looked = $state.raw<Picked | null>(null);
  /** Where on it the preview is. */
  centre = $state<Point>(MIDDLE);
  recipe = $state<PhotoRecipe | null>(null);

  /** The preset that is the default, or the choices the API starts with. */
  begin(options: PhotoOptions, presets: PhotoPreset[]): void {
    const preset = presets.find((one) => one.default);
    this.recipe ??= preset ? recipeOf(preset) : firstRecipe(options);
  }

  /** A folder that is chosen has this photo or folder in it. */
  covers = (root: string, path: string): boolean =>
    this.chosen.some((one) => holds(one, root, path));

  has = (picked: Picked): boolean => this.chosen.some((one) => same(one, picked));

  toggle(picked: Picked): void {
    const { root, entry } = picked;
    if (this.has(picked)) {
      this.chosen = this.chosen.filter((one) => !same(one, picked));
      if (this.looked && same(this.looked, picked)) {
        this.#look(this.chosen.findLast((one) => !one.entry.is_dir) ?? null);
      }
      return;
    }
    if (!entry.is_dir) this.#look(picked);
    if (this.covers(root, entry.path)) return;
    // What a folder brings along is not chosen a second time.
    this.chosen = [
      ...this.chosen.filter((one) => !holds(picked, one.root, one.entry.path)),
      picked,
    ];
  }

  /** A folder that was deleted. */
  forget(root: string, path: string): void {
    const gone = (one: Picked) =>
      one.root === root && (one.entry.path === path || one.entry.path.startsWith(`${path}/`));
    this.chosen = this.chosen.filter((one) => !gone(one));
    if (this.looked && gone(this.looked)) this.#look(null);
    if (this.root === root && (this.path === path || this.path.startsWith(`${path}/`))) {
      this.path = '';
    }
  }

  #look(picked: Picked | null): void {
    this.looked = picked;
    this.centre = MIDDLE;
  }

  /** Takes the settings of a version that was seen, for what is chosen. */
  use({ scale, engine, settings }: Omit<PhotoRecipe, 'kind'>): void {
    this.recipe = { scale, kind: this.recipe?.kind ?? 'photo', engine, settings: { ...settings } };
  }

  clear(): void {
    this.chosen = [];
    this.#look(null);
  }

  reset(): void {
    this.clear();
    this.root = this.path = '';
    this.recipe = null;
  }
}

export const photoWork = new PhotoWork();
