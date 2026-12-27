import type { Choice } from '#lib/api/types.js';

export const labelOf = <V>(choices: Choice<V>[], value: V): string =>
  choices.find((choice) => choice.value === value)?.label ?? String(value);

/** Several values in words, in the order given. */
export const labelsOf = <V>(choices: Choice<V>[], values: V[]): string =>
  values.map((value) => labelOf(choices, value)).join(', ');

/** Value to label, for a filter. */
export const labels = (choices: Choice<string>[]): Record<string, string> =>
  Object.fromEntries(choices.map((choice) => [choice.value, choice.label]));

/** What the form starts with. */
export const defaultOf = <V>(choices: Choice<V>[]): V =>
  (choices.find((choice) => choice.default) ?? choices[0]).value;
