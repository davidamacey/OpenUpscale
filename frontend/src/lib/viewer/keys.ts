/** The viewer's keyboard shortcuts. */
export type Command =
  | { do: 'toggle' | 'loop' | 'fit' | 'original' | 'true-pixels' }
  | { do: 'layout'; layout: 'side' | 'wipe' }
  | { do: 'show'; index: number }
  | { do: 'step'; frames: number }
  | { do: 'skip'; seconds: number }
  | { do: 'zoom'; factor: number };

export function commandFor(key: string, outputs: number): Command | null {
  if (/^[1-6]$/.test(key)) {
    const index = Number(key) - 1;
    return index < outputs ? { do: 'show', index } : null;
  }
  const commands: Record<string, Command> = {
    ' ': { do: 'toggle' },
    l: { do: 'loop' },
    s: { do: 'layout', layout: 'side' },
    w: { do: 'layout', layout: 'wipe' },
    o: { do: 'original' },
    t: { do: 'true-pixels' },
    '0': { do: 'fit' },
    ',': { do: 'step', frames: -1 },
    '.': { do: 'step', frames: 1 },
    ArrowLeft: { do: 'skip', seconds: -1 },
    ArrowRight: { do: 'skip', seconds: 1 },
    '+': { do: 'zoom', factor: 1.5 },
    '=': { do: 'zoom', factor: 1.5 },
    '-': { do: 'zoom', factor: 1 / 1.5 },
  };
  return commands[key.length === 1 ? key.toLowerCase() : key] ?? null;
}
