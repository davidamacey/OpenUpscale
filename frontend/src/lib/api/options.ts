/** The contract's fixed choices, with their labels. No endpoint serves these lists. */
import type { Height, Motion, SourceKind } from './types';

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

export const HEIGHTS: Height[] = [480, 720, 1080, 2160];

export const sourceKinds = Object.keys(SOURCE_KINDS) as SourceKind[];
export const motions = Object.keys(MOTIONS) as Motion[];
