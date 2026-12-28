import { describe, expect, it } from 'vitest';
import type { Batch, JobSummary } from './api/types';
import { byBatch, queuedNote } from './jobs';

describe('queuedNote', () => {
  const nothing = { batch: null, already: 0, finished: 0, hd: 0, skipped: 0, too_long: 0 };
  const batch = (queued: number) => ({ queued }) as Batch;

  it('counts the videos, and says when some were left out', () => {
    expect(queuedNote({ ...nothing, batch: batch(1) })).toBe('Queued 1 video');
    expect(
      queuedNote({ batch: batch(2), already: 1, finished: 2, hd: 4, skipped: 3, too_long: 1 })
    ).toBe(
      'Queued 2 videos. 1 was in the queue already. Skipped 2 already finished. ' +
        'Skipped 4 that are HD already. Left out 3 with an unreadable file name. ' +
        'Left out 1 with a file name too long to upscale: shorten it'
    );
    expect(queuedNote({ ...nothing, finished: 1 })).toBe(
      'Queued 0 videos. Skipped 1 already finished'
    );
  });
});

describe('byBatch', () => {
  it('keeps the order, so a video moved to the top stands alone', () => {
    const job = (id: string, batch: string | null) =>
      ({ id, batch: batch && { id: batch, label: batch } }) as JobSummary;
    const jobs = [job('3', 'x'), job('9', 'y'), job('1', 'x'), job('2', 'x'), job('4', null)];
    const groups = byBatch(jobs).map((group) => group.jobs.map((j) => j.id));
    expect(groups).toEqual([['3'], ['9'], ['1', '2'], ['4']]);
  });
});
