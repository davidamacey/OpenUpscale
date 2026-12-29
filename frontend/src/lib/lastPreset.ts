import type { Preset, Round } from '#lib/api/types.js';

const key = (root: string) => `openupscale:preset:${root}`;

/** The preset used last for this media folder; at first the preferred one, or the one made for the folder. */
export function startPreset(
  presets: Preset[],
  root: string,
  storage: Pick<Storage, 'getItem'>,
  preferred: string | null = null
): Preset | undefined {
  let last: string | null = null;
  try {
    last = storage.getItem(key(root));
  } catch {
    // A blocked storage only loses the choice.
  }
  return (
    presets.find((preset) => preset.id === last) ??
    presets.find((preset) => preset.id === preferred) ??
    presets.find((preset) => preset.roots.includes(root)) ??
    presets[0]
  );
}

export function rememberPreset(storage: Pick<Storage, 'setItem'>, root: string, id: string): void {
  try {
    storage.setItem(key(root), id);
  } catch {
    // As above.
  }
}

/** The presets that follow the model judged best for a kind of source, for "used by". */
export const followers = (presets: Preset[], kind: Round['source_kind']): string =>
  presets
    .filter((preset) => preset.source_kind === kind && preset.engine === null)
    .map((preset) => preset.name)
    .join(', ');
