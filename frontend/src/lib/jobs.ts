import type { Job, QueuedJobs } from './api/types';

export const isActive = (job: Job) => job.status === 'queued' || job.status === 'running';

export function queuedNote({ jobs, skipped }: QueuedJobs): string {
  const queued = jobs.length === 1 ? 'Queued 1 video' : `Queued ${jobs.length} videos`;
  return skipped ? `${queued}. Left out ${skipped} with an unreadable file name` : queued;
}
