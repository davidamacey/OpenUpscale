import { describe, expect, it } from 'vitest';
import { commandFor } from './keys';

describe('keys', () => {
  it('shows an output only when the clip has it', () => {
    expect(commandFor('3', 3)).toEqual({ do: 'show', index: 2 });
    expect(commandFor('4', 3)).toBeNull();
    expect(commandFor('L', 3)).toEqual({ do: 'loop' });
    expect(commandFor('x', 3)).toBeNull();
  });
});
