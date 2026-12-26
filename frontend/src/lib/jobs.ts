import type { Job } from './api/types';

export const isActive = (job: Job) => job.status === 'queued' || job.status === 'running';

/** The list with `fresh` laid over it: known jobs are replaced, new ones go first. */
export function mergeJobs(list: Job[], fresh: Job[]): Job[] {
  const byId = new Map(fresh.map((j) => [j.id, j]));
  const known = new Set(list.map((j) => j.id));
  return [...fresh.filter((j) => !known.has(j.id)), ...list.map((j) => byId.get(j.id) ?? j)];
}
