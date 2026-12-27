import { expect, it } from 'vitest';
import { defaultOf, labelOf, labels } from './choices';
import type { Choice } from './api/types';

const choice = (value: string, label: string, isDefault = false): Choice<string> => ({
  value,
  label,
  help: '',
  default: isDefault,
  supported: true,
  reason: null,
});
const some = [choice('a', 'First'), choice('b', 'Second', true)];

it('finds words and the default, and shows a value the server no longer lists', () => {
  expect(labelOf(some, 'b')).toBe('Second');
  expect(labelOf(some, 'gone')).toBe('gone');
  expect(defaultOf(some)).toBe('b');
  expect(defaultOf(some.slice(0, 1))).toBe('a');
  expect(labels(some)).toEqual({ a: 'First', b: 'Second' });
});
