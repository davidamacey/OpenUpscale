import { expect, it } from 'vitest';
import { ENGINES, OPTIONS, QUEUE, SYSTEM } from '../tests/server';
import { diagnosis } from './diagnosis';

it('says what the machine can do, and names no folder of it', () => {
  const text = diagnosis(SYSTEM, OPTIONS, ENGINES, { ...QUEUE, waiting: 2, hold: 'paused' });
  expect(text.split('\n')).toEqual([
    'OpenUpscale 0.1.0',
    'Worker: online',
    'Card 0: Test card, 2000 of 24000 MB in use, encodes hevc and h264',
    'Encoders: Hevc 8-bit and 10-bit, H264 8-bit, Av1 no',
    'Models ready: lanczos, span',
    'Models missing: vsr',
    'Folder tv: 100 GB free, read only',
    'Folder movies: empty, 100 GB free, read only',
    'Queue: 2 waiting, paused',
    'Plex: off',
    'AI grade: off, faces off',
  ]);
  expect(text).not.toContain('/');
});
