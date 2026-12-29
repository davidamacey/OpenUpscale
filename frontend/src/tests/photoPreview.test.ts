import { render, screen, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import PreviewView from '#lib/components/preview/PreviewView.svelte';
import { photoWork } from '#lib/stores/photoWork.svelte.js';
import type { Preview, PreviewOutput } from '#lib/api/types.js';
import { openAt, visits } from './navigation.svelte';
import { answer, changes, photo, PHOTO_ENGINES } from './server';

vi.mock('$app/state', () => import('./navigation.svelte'));
vi.mock('$app/navigation', () => import('./navigation.svelte'));

const settings = { format: 'png' as const, quality: 95, clean: 'noise' as const, location: true };
const output = (id: string, label: string, engine: string): PreviewOutput => ({
  id,
  label,
  status: 'done',
  video_url: null,
  picture_url: `/api/previews/p1/outputs/${id}/picture`,
  note: null,
  engine,
  height: null,
  aspect: 'source',
  cleanup: [],
  output_settings: null,
  scale: 4,
  photo_settings: settings,
  time_s: { low: 60, high: 60 },
  size_bytes: { low: 8e6, high: 8e6 },
  can_queue: engine !== 'lanczos',
});
const preview: Preview = {
  id: 'p1',
  media: 'photo',
  source: 'pictures/Summer/a.jpg',
  start_s: null,
  seconds: null,
  motion: null,
  area: { x: 10, y: 20, w: 512, h: 512 },
  status: 'done',
  frame_rate: 0,
  waits_for: null,
  note: null,
  hidden: false,
  created_at: '2026-12-28T10:00:00Z',
  original: { status: 'done', video_url: null },
  original_picture_url: '/api/previews/p1/original/picture',
  outputs: [output('plain', 'Plain resize', 'lanczos'), output('best', 'Web photo', 'webphoto')],
};
const open = async () => {
  render(PreviewView, { id: 'p1' });
  return within(await screen.findByRole('article', { name: 'Web photo' }));
};

beforeEach(() => {
  openAt('/previews/p1');
  answer('GET /engines', () => PHOTO_ENGINES);
  answer('GET /previews/p1', () => preview);
});

describe('a preview of a photo', () => {
  it('compares pictures, and says what the whole photo takes', async () => {
    const card = await open();
    expect(screen.getByText('pictures/Summer/a.jpg, 512 x 512 pixels at 10, 20')).toBeVisible();
    expect(screen.getByRole('slider', { name: 'Wipe position' })).toBeVisible();
    expect(screen.getByRole('img', { name: 'Web photo' })).toHaveAttribute(
      'src',
      '/api/previews/p1/outputs/best/picture'
    );
    expect(document.querySelector('video')).toBeNull();
    expect(screen.getByRole('link', { name: 'Photos' })).toHaveAttribute('href', '/photos');
    for (const chip of ['4x', 'Png', 'Noise']) expect(card.getByText(chip)).toBeVisible();
    expect(card.getByText(/whole photo.*1 min, and 8\.0 MB/s)).toBeVisible();
  });

  it('upscales the photo with one of them', async () => {
    answer('POST /previews/p1/outputs/best/queue', () => ({ batch: { queued: 1 } }));
    const card = await open();
    await userEvent.click(card.getByRole('button', { name: 'Upscale this photo' }));
    expect(changes).toEqual([['POST /previews/p1/outputs/best/queue', {}]]);
    expect(await card.findByRole('link', { name: 'See it on Photos' })).toBeVisible();
  });

  it('takes the settings back to everything that was chosen', async () => {
    photoWork.toggle({ root: 'pictures', entry: photo('x.jpg') });
    photoWork.toggle({ root: 'pictures', entry: photo('y.jpg') });
    const card = await open();
    await userEvent.click(card.getByRole('button', { name: 'Use for all 2 chosen' }));
    expect(photoWork.recipe).toMatchObject({ scale: 4, engine: 'webphoto', settings });
    expect(photoWork.chosen).toHaveLength(2);
    expect(visits.map(([to]) => to)).toEqual(['/photos']);
  });
});
