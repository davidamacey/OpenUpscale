import { render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import QueueForm from '#lib/components/media/QueueForm.svelte';
import PreviewView from '#lib/components/preview/PreviewView.svelte';
import JobCard from '#lib/components/queue/JobCard.svelte';
import type { Preview, PreviewOutput } from '#lib/api/types.js';
import { openAt, visits } from './navigation.svelte';
import { answer, changes, ENGINES, job, PRESETS, refuse, WRITTEN } from './server';

vi.mock('$app/state', () => import('./navigation.svelte'));
vi.mock('$app/navigation', () => import('./navigation.svelte'));

const output = (id: string, label: string, changed: Partial<PreviewOutput> = {}) => ({
  id,
  label,
  status: 'done' as const,
  video_url: `/api/previews/p1/outputs/${id}/video`,
  picture_url: null,
  note: null,
  engine: 'span',
  height: 1080 as const,
  aspect: 'source' as const,
  cleanup: ['deblock' as const],
  output_settings: WRITTEN,
  scale: null,
  photo_settings: null,
  time_s: { low: 600, high: 1200 },
  size_bytes: { low: 700_000_000, high: 1_300_000_000 },
  can_queue: true,
  ...changed,
});
const preview = (changed: Partial<Preview> = {}): Preview => ({
  id: 'p1',
  media: 'video',
  source: 'tv/Show/one.mkv',
  start_s: 60,
  seconds: 8,
  motion: 'auto',
  area: null,
  status: 'done',
  frame_rate: 25,
  waits_for: null,
  note: null,
  hidden: false,
  created_at: '2026-12-26T10:00:00Z',
  original: { status: 'done', video_url: '/api/previews/p1/original', picture_url: null },
  outputs: [output('plain', 'Plain resize', { engine: 'lanczos' }), output('film', 'Film')],
  ...changed,
});
const waiting = (text: string | null) =>
  preview({
    status: 'queued',
    waits_for: text,
    original: { status: 'queued', video_url: null, picture_url: null },
    outputs: preview().outputs.map((o) => ({ ...o, status: 'queued', video_url: null })),
  });

beforeEach(() => openAt('/videos'));

describe('asking for a preview', () => {
  const form = (path = 'Show/one.mkv') =>
    render(QueueForm, {
      root: 'movies',
      path,
      duration: 100,
      engines: ENGINES,
      presets: PRESETS,
    });
  const ask = () => screen.getByRole('button', { name: 'Preview' });

  it('starts a fifth of the way in, and opens the preview', async () => {
    answer('POST /previews', () => preview());
    form();
    expect(screen.getByLabelText('Start (m:ss)')).toHaveValue('0:20');
    await userEvent.click(ask());
    expect(changes).toEqual([
      [
        'POST /previews',
        {
          root: 'movies',
          path: 'Show/one.mkv',
          start_s: 20,
          seconds: 8,
          settings: [{ preset_id: 'film', overrides: {} }],
        },
      ],
    ]);
    expect(visits.map(([address]) => address)).toEqual(['/previews/p1']);
  });

  it('compares up to three settings', async () => {
    answer('POST /previews', () => preview());
    form();
    await userEvent.click(screen.getByRole('button', { name: 'Compare with other settings' }));
    await userEvent.selectOptions(screen.getByLabelText('Model'), 'lanczos');
    await userEvent.click(screen.getByRole('button', { name: 'Compare with other settings' }));
    expect(screen.queryByRole('button', { name: 'Compare with other settings' })).toBeNull();
    await userEvent.selectOptions(screen.getByLabelText('Output height'), '480');
    await userEvent.click(screen.getAllByRole('button', { name: /^Leave out/ })[0]);
    await userEvent.click(ask());
    const [[, sent]] = changes as [string, { settings: unknown }][];
    expect(sent.settings).toEqual([
      { preset_id: 'film', overrides: { engine: 'lanczos' } },
      { preset_id: 'film', overrides: { engine: 'lanczos', height: 480 } },
    ]);
  });

  it('says why one is refused, and stays', async () => {
    answer('POST /previews', () => refuse(409, 'this part is in a blind round'));
    form();
    await userEvent.click(ask());
    expect(visits).toEqual([]);
    expect(ask()).toBeEnabled();
  });

  it('is not offered for a folder', () => {
    render(QueueForm, {
      root: 'movies',
      path: 'Show',
      folder: true,
      engines: ENGINES,
      presets: PRESETS,
    });
    expect(screen.queryByRole('button', { name: 'Preview' })).toBeNull();
  });
});

describe('a preview', () => {
  const visible = (container: HTMLElement) =>
    [...container.querySelectorAll('figure')]
      .filter((f) => f.getAttribute('aria-hidden') !== 'true')
      .map((f) => f.textContent?.trim());

  it('says what it waits for, and opens by itself', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      let now = waiting('It starts after the video that is being upscaled, in about 4 min.');
      answer('GET /previews/p1', () => now);
      render(PreviewView, { id: 'p1' });
      expect(await screen.findByText(/in about 4 min/)).toBeVisible();
      expect(screen.queryByRole('button', { name: 'Play' })).toBeNull();
      now = preview();
      await vi.advanceTimersByTimeAsync(2100);
      expect(screen.getByRole('button', { name: 'Play' })).toBeVisible();
    } finally {
      vi.useRealTimers();
    }
  });

  it('is cancelled on request', async () => {
    answer('GET /previews/p1', () => waiting(null));
    answer('POST /previews/p1/cancel', () => preview({ status: 'cancelled' }));
    render(PreviewView, { id: 'p1' });
    await userEvent.click(await screen.findByRole('button', { name: 'Cancel' }));
    expect(await screen.findByText('Cancelled')).toBeVisible();
  });

  it('opens on a slider between the plain resize and the settings, which the keyboard moves', async () => {
    answer('GET /previews/p1', () => preview());
    const { container } = render(PreviewView, { id: 'p1' });
    const slider = await screen.findByRole<HTMLInputElement>('slider', { name: 'Wipe position' });
    expect(visible(container)).toEqual(['Plain resize', 'Film']);
    expect(slider).toHaveAttribute('type', 'range');
    slider.focus();
    expect(slider).toHaveFocus();
    await userEvent.selectOptions(screen.getByLabelText('Compare with'), 'Original');
    expect(visible(container)).toEqual(['Original', 'Film']);
    // What is shown is never compared with itself.
    await userEvent.selectOptions(screen.getByLabelText('Compare with'), 'Plain resize');
    await userEvent.click(screen.getByRole('button', { name: '1 Plain resize' }));
    expect(visible(container)).toEqual(['Original', 'Plain resize']);
    expect(screen.queryByRole('region', { name: 'Blind viewer' })).toBeNull();
    expect(screen.getByText(/not a blind result/i)).toBeVisible();
  });

  it('says what the whole video would cost, and queues it with those settings', async () => {
    answer('GET /previews/p1', () => preview());
    answer('POST /previews/p1/outputs/film/queue', () => ({
      batch: { queued: 1 },
      already: 0,
      finished: 0,
      hd: 0,
      skipped: 0,
      too_long: 0,
    }));
    render(PreviewView, { id: 'p1' });
    const film = within(await screen.findByRole('article', { name: 'Film' }));
    expect(film.getByText(/10 min to 20 min/)).toBeVisible();
    expect(film.getByText(/700\.0 MB to 1\.30 GB/)).toBeVisible();
    await userEvent.click(
      film.getByRole('button', { name: 'Queue the whole file with these settings' })
    );
    expect(changes).toEqual([['POST /previews/p1/outputs/film/queue', {}]]);
    expect(await film.findByRole('link', { name: 'See the queue' })).toBeVisible();
  });

  it('shows nothing of a part that is judged blind', async () => {
    answer('GET /previews/p1', () =>
      preview({
        hidden: true,
        original: { status: 'done', video_url: null, picture_url: null },
        outputs: preview().outputs.map((o) => ({ ...o, video_url: null })),
      })
    );
    const { container } = render(PreviewView, { id: 'p1' });
    expect(await screen.findByText(/in a blind round/)).toBeVisible();
    expect(container.querySelector('video, figure')).toBeNull();
  });

  it('says which settings failed and shows the others', async () => {
    const failed = output('two', 'Mine', { status: 'failed', video_url: null, note: 'no memory' });
    answer('GET /previews/p1', () => preview({ outputs: [...preview().outputs, failed] }));
    render(PreviewView, { id: 'p1' });
    expect(await screen.findByText('no memory')).toBeVisible();
    expect(screen.queryByRole('button', { name: '3 Mine' })).toBeNull();
  });
});

describe('checking a result', () => {
  it('compares a finished file with its source', async () => {
    answer('POST /jobs/j1/preview', () => preview());
    render(JobCard, {
      job: job('j1', 'done', { output: 'tv/j1.mkv' }),
      engine: 'x',
      onchanged() {},
    });
    await userEvent.click(screen.getByRole('button', { name: 'Check the result' }));
    await waitFor(() => expect(visits.map(([to]) => to)).toEqual(['/previews/p1']));
    expect(changes).toEqual([['POST /jobs/j1/preview', {}]]);
  });

  it('is offered for a finished file only', () => {
    render(JobCard, { job: job('j1', 'failed'), engine: 'x', onchanged() {} });
    expect(screen.queryByRole('button', { name: 'Check the result' })).toBeNull();
  });
});
