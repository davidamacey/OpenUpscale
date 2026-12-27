import { describe, expect, it } from 'vitest';
import type { Job } from './api/types';
import { mergeJobs, queuedNote } from './jobs';

const job = (id: string, status: Job['status']) => ({ id, status }) as Job;

describe('mergeJobs', () => {
  it('updates known jobs in place, puts new ones first and keeps older pages', () => {
    const list = [job('b', 'running'), job('a', 'done')];
    const merged = mergeJobs(list, [job('c', 'queued'), job('b', 'done')]);
    expect(merged.map((j) => `${j.id}:${j.status}`)).toEqual(['c:queued', 'b:done', 'a:done']);
  });
});

describe('queuedNote', () => {
  it('counts the videos, and says when some were left out', () => {
    const jobs = [job('a', 'queued')];
    expect(queuedNote({ jobs, skipped: 0 })).toBe('Queued 1 video');
    expect(queuedNote({ jobs: [...jobs, ...jobs], skipped: 3 })).toBe(
      'Queued 2 videos. Left out 3 with an unreadable file name'
    );
  });
});
