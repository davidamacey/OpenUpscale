import { describe, expect, it } from 'vitest';
import { formatTime, parseTime } from './format';

describe('times', () => {
  it('reads seconds, minutes and hours', () => {
    expect([parseTime('90'), parseTime('1:30'), parseTime('1:02:03')]).toEqual([90, 90, 3723]);
  });

  it('refuses anything else', () => {
    expect(['', 'a', '-5', '1::2', '1:2:3:4'].map(parseTime)).toEqual([
      null,
      null,
      null,
      null,
      null,
    ]);
  });

  it('writes them back', () => {
    expect([formatTime(5), formatTime(90), formatTime(3723)]).toEqual(['0:05', '1:30', '1:02:03']);
  });
});
