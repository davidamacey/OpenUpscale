import type { Job, QueuedJobs } from './api/types';

export const isActive = (job: Job) => job.status === 'queued' || job.status === 'running';

export function queuedNote({ jobs, finished, skipped }: QueuedJobs): string {
  const queued = jobs.length === 1 ? 'Queued 1 video' : `Queued ${jobs.length} videos`;
  const parts = [queued];
  if (finished) parts.push(`Skipped ${finished} already finished`);
  if (skipped) parts.push(`Left out ${skipped} with an unreadable file name`);
  return parts.join('. ');
}
