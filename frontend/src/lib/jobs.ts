import type { Batch, JobProgress, JobSummary, Media, PhotoPlan, QueuedBatch } from './api/types';
import { labelOf } from './choices';
import { formatTime } from './format';
import { optionsStore } from './stores/options.svelte';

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

/** For example "4 of 8 done, 1 failed". */
export function batchCounts({ done, failed, cancelled }: Batch, total: number): string {
  const parts = [`${done} of ${total} done`];
  if (failed) parts.push(`${failed} failed`);
  if (cancelled) parts.push(`${cancelled} cancelled`);
  return parts.join(', ');
}

/** What is being done with a file now, how far it is, and how long it still takes. */
export function progressText(
  { media }: Pick<JobSummary, 'media'>,
  { stage, frames_done, frames_total, fps, left_s }: JobProgress
): string {
  const parts = [labelOf(optionsStore.all.job_stages, stage)];
  if (media === 'photo') {
    // A photo is worked on in parts, which say nothing to people.
    if (frames_done !== null && frames_total) {
      parts.push(`${Math.floor((100 * frames_done) / frames_total)}%`);
    }
  } else if (frames_done) {
    parts.push(
      `frame ${frames_done}${frames_total ? ` of ${frames_total}` : ''}${fps ? ` at ${fps.toFixed(1)} fps` : ''}`
    );
  }
  if (left_s !== null) parts.push(`${formatTime(left_s)} left`);
  return parts.join(', ');
}
