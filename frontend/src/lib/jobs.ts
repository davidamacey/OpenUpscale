import type { JobSummary, QueuedBatch } from './api/types';

export const isActive = (job: JobSummary) => job.status === 'queued' || job.status === 'running';

/** Neighbours that were queued together. */
export function byBatch(jobs: JobSummary[]): { batch: JobSummary['batch']; jobs: JobSummary[] }[] {
  const groups: { batch: JobSummary['batch']; jobs: JobSummary[] }[] = [];
  for (const job of jobs) {
    const last = groups.at(-1);
    if (last && job.batch && last.batch?.id === job.batch.id) last.jobs.push(job);
    else groups.push({ batch: job.batch, jobs: [job] });
  }
  return groups;
}

export function queuedNote({ batch, already, finished, skipped }: QueuedBatch): string {
  const number = batch?.queued ?? 0;
  const parts = [`Queued ${number} ${number === 1 ? 'video' : 'videos'}`];
  if (already) parts.push(`${already} ${already === 1 ? 'was' : 'were'} in the queue already`);
  if (finished) parts.push(`Skipped ${finished} already finished`);
  if (skipped) parts.push(`Left out ${skipped} with an unreadable file name`);
  return parts.join('. ');
}
