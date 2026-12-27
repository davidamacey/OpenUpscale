import { describe, expect, it } from 'vitest';
import { formatDuration, formatTime, parseTime } from './format';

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

it('says about how long something takes', () => {
  expect([20, 300, 7200, 7800, 260_000].map(formatDuration)).toEqual([
    '1 min',
    '5 min',
    '2 h',
    '2 h 10 min',
    '3 days',
  ]);
});
