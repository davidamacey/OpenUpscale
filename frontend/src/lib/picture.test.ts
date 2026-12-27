import { afterEach, expect, it, vi } from 'vitest';
import { retryDelay } from './picture';

const answer = (status: number, headers = {}) =>
  vi.stubGlobal('fetch', async () => new Response(null, { status, headers }));

afterEach(() => vi.unstubAllGlobals());

it('waits as long as a busy server asks, and longer each time', async () => {
  answer(503, { 'Retry-After': '5' });
  const first = await retryDelay('/thumb', 1);
  const third = await retryDelay('/thumb', 3);
  expect(first).toBeGreaterThanOrEqual(5000);
  expect(first).toBeLessThan(10_000);
  expect(third).toBeGreaterThanOrEqual(15_000);
});

it('gives up when there is no picture, or after five tries', async () => {
  answer(404);
  expect(await retryDelay('/thumb', 1)).toBeNull();
  answer(503);
  expect(await retryDelay('/thumb', 5)).toBeNull();
});

it('shows a picture that arrived in the meantime at once', async () => {
  answer(200);
  expect(await retryDelay('/thumb', 1)).toBe(0);
});
