import type { Engine, ModelState, PhotoOptions, Preset } from './api/types';

/** Changes by itself, so the page goes on asking. */
export const isMoving = ({ state }: Engine) =>
  ['waiting', 'downloading', 'checking', 'removing'].includes(state);

export const STATES: Record<ModelState, { text: string; chip: string }> = {
  'built-in': { text: 'Built in', chip: 'chip-success' },
  unavailable: { text: 'Cannot run here', chip: '' },
  ready: { text: 'Ready', chip: 'chip-success' },
  missing: { text: 'Not downloaded', chip: '' },
  waiting: { text: 'Waiting', chip: 'chip-warn' },
  downloading: { text: 'Downloading', chip: 'chip-warn' },
  checking: { text: 'Checking', chip: 'chip-warn' },
  removing: { text: 'Removing', chip: 'chip-warn' },
  damaged: { text: 'Damaged', chip: 'chip-danger' },
  failed: { text: 'Failed', chip: 'chip-danger' },
};

export function stateText({ state, bytes_done, size_bytes }: Engine): string {
  const { text } = STATES[state];
  return state === 'downloading'
    ? `${text}, ${Math.floor((100 * bytes_done) / size_bytes)}%`
    : text;
}

/** The kinds of photo that use the model, as long as nobody picks another. */
export const photoKinds = (engine: Engine, options: PhotoOptions | null) =>
  (options?.kinds ?? []).filter((kind) => kind.engine === engine.id).map((kind) => kind.label);

/** The kinds of source whose built-in preset uses the model, and on what ground. */
export function usedFor(engine: Engine, presets: Preset[]) {
  const kinds = (basis: Preset['basis']) =>
    presets
      .filter((p) => p.built_in && p.uses === engine.id && p.basis === basis)
      .flatMap((p) => p.source_kind ?? []);
  return { judged: kinds('judged'), suggested: kinds('suggested') };
}
