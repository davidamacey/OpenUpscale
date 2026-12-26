import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { poll } from './poll';

describe('poll', () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it('repeats until the tick answers false', async () => {
    const tick = vi.fn(async () => tick.mock.calls.length < 3);
    poll(tick, 100);
    await vi.advanceTimersByTimeAsync(1000);
    expect(tick).toHaveBeenCalledTimes(3);
  });

  it('keeps going after a failure, and stops when told', async () => {
    const tick = vi.fn(async (): Promise<boolean> => {
      throw new Error('offline');
    });
    const stop = poll(tick, 100);
    await vi.advanceTimersByTimeAsync(250);
    expect(tick).toHaveBeenCalledTimes(3);
    stop();
    await vi.advanceTimersByTimeAsync(1000);
    expect(tick).toHaveBeenCalledTimes(3);
  });
});
