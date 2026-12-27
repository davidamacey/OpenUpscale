/** Labels for the contract's fixed choices. No endpoint serves these; a choice left out fails the type check. */
import type { Height, Job, Motion, Resolution, Round, SourceKind } from './types';

export const SOURCE_KINDS: Record<SourceKind, string> = {
  'live-action': 'Live action',
  film: 'Film',
  interlaced: 'Interlaced',
  'black-and-white': 'Black and white',
  animation: 'Animation',
  'home-video': 'Home video',
};

export const MOTIONS: Record<Motion, string> = {
  auto: 'Detect automatically',
  progressive: 'Progressive',
  ivtc: 'Inverse telecine',
  match: 'Field match',
  bob: 'Deinterlace (bob)',
};

export const RESOLUTIONS: Record<Resolution, string> = {
  sd: 'SD (up to 576p)',
  hd: 'HD (up to 1080p)',
  uhd: 'Above 1080p',
};

export const ROUND_STATUSES: Record<Round['status'], string> = {
  rendering: 'Rendering',
  ready: 'Ready',
  scored: 'Scored',
  failed: 'Failed',
  cancelled: 'Cancelled',
};

export const JOB_STATUSES: Record<Job['status'], string> = {
  queued: 'Queued',
  running: 'Running',
  done: 'Done',
  failed: 'Failed',
  cancelled: 'Cancelled',
};

const HEIGHT_CHOICES: Record<Height, true> = { 480: true, 720: true, 1080: true, 2160: true };

export const HEIGHTS = Object.keys(HEIGHT_CHOICES).map(Number) as Height[];

export const sourceKinds = Object.keys(SOURCE_KINDS) as SourceKind[];
export const motions = Object.keys(MOTIONS) as Motion[];
