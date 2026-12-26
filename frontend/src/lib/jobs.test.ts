import { describe, expect, it } from 'vitest';
import type { Job } from './api/types';
import { mergeJobs } from './jobs';

const job = (id: string, status: Job['status']) => ({ id, status }) as Job;

describe('mergeJobs', () => {
  it('updates known jobs in place, puts new ones first and keeps older pages', () => {
    const list = [job('b', 'running'), job('a', 'done')];
    const merged = mergeJobs(list, [job('c', 'queued'), job('b', 'done')]);
    expect(merged.map((j) => `${j.id}:${j.status}`)).toEqual(['c:queued', 'b:done', 'a:done']);
  });
});
