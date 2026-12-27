import { describe, expect, it } from 'vitest';
import { commandFor } from './keys';

describe('keys', () => {
  it('shows an output only when the clip has it', () => {
    expect(commandFor('3', 3)).toEqual({ do: 'show', index: 2 });
    expect(commandFor('4', 3)).toBeNull();
    expect(commandFor('L', 3)).toEqual({ do: 'loop' });
    expect(commandFor('x', 3)).toBeNull();
  });

  it.each([
    [' ', { do: 'toggle' }],
    ['l', { do: 'loop' }],
    ['s', { do: 'layout', layout: 'side' }],
    ['w', { do: 'layout', layout: 'wipe' }],
    ['o', { do: 'original' }],
    ['t', { do: 'true-pixels' }],
    ['0', { do: 'fit' }],
    [',', { do: 'step', frames: -1 }],
    ['.', { do: 'step', frames: 1 }],
    ['ArrowLeft', { do: 'skip', seconds: -1 }],
    ['ArrowRight', { do: 'skip', seconds: 1 }],
    ['+', { do: 'zoom', factor: 1.5 }],
    ['=', { do: 'zoom', factor: 1.5 }],
    ['-', { do: 'zoom', factor: 1 / 1.5 }],
  ])('does with %j what the shortcut list says', (key, command) => {
    expect(commandFor(key, 3)).toEqual(command);
  });
});
