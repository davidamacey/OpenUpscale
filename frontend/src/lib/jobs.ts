import type { JobSummary, Media, PhotoPlan, QueuedBatch } from './api/types';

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

export const videos = (number: number) => `${number} ${number === 1 ? 'video' : 'videos'}`;

export const photos = (number: number) => `${number} ${number === 1 ? 'photo' : 'photos'}`;

/** Why photos are left out, each with how many of them. */
export function photosLeftOut(
  plan: Pick<PhotoPlan, 'finished' | 'already' | 'refused' | 'skipped' | 'too_long'>
): string[] {
  const { finished, already, refused, skipped, too_long } = plan;
  const lines: [number, string, string][] = [
    [finished, 'has an upscale already', 'have an upscale already'],
    [already, 'is in the queue already', 'are in the queue already'],
    [refused, 'cannot be taken', 'cannot be taken'],
    [skipped, 'has an unreadable file name', 'have an unreadable file name'],
    [
      too_long,
      'has a file name too long to upscale: shorten it',
      'have file names too long to upscale: shorten them',
    ],
  ];
  return lines
    .filter(([number]) => number)
    .map(([number, one, many]) => `${number} ${number === 1 ? one : many}`);
}

export function queuedNote(queued: QueuedBatch, media: Media = 'video'): string {
  const count = media === 'photo' ? photos : videos;
  const { batch, already, finished, hd, skipped, too_long } = queued;
  const parts = [`Queued ${count(batch?.queued ?? 0)}`];
  if (already) parts.push(`${already} ${already === 1 ? 'was' : 'were'} in the queue already`);
  if (finished) parts.push(`Skipped ${finished} already finished`);
  if (hd) parts.push(`Skipped ${hd} that ${hd === 1 ? 'is' : 'are'} HD already`);
  if (skipped) parts.push(`Left out ${skipped} with an unreadable file name`);
  if (too_long) parts.push(`Left out ${too_long} with a file name too long to upscale: shorten it`);
  return parts.join('. ');
}
