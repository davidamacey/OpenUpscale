import type { Job } from './api/types';

export const isActive = (job: Job) => job.status === 'queued' || job.status === 'running';
