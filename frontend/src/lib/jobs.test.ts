import { describe, expect, it } from 'vitest';
import type { Job } from './api/types';
import { queuedNote } from './jobs';

const job = (id: string, status: Job['status']) => ({ id, status }) as Job;

describe('queuedNote', () => {
  it('counts the videos, and says when some were left out', () => {
    const jobs = [job('a', 'queued')];
    expect(queuedNote({ jobs, skipped: 0 })).toBe('Queued 1 video');
    expect(queuedNote({ jobs: [...jobs, ...jobs], skipped: 3 })).toBe(
      'Queued 2 videos. Left out 3 with an unreadable file name'
    );
  });
});
