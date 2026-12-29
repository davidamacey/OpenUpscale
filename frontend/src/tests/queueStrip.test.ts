import { render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import QueueStrip from '#lib/components/queue/QueueStrip.svelte';
import type { Batch, Job } from '#lib/api/types.js';
import { toast } from '#lib/stores/toast.svelte.js';
import { answer, changes, job, page, QUEUE, refuse } from './server';

const batch = (changed: Partial<Batch> = {}): Batch => ({
  id: 'b',
  label: 'pictures/Summer',
  media: 'photo',
  created_at: '2026-12-28T10:00:00Z',
  queued: 3,
  running: 1,
  done: 4,
  failed: 0,
  cancelled: 0,
  ...changed,
});
const VIDEOS = batch({ id: 'v', label: 'tv/Show', media: 'video' });
const photo = (id: string, status: Job['status'], changed: Partial<Job> = {}) =>
  job(id, status, {
    media: 'photo',
    source: `pictures/${id}.jpg`,
    batch: { id: 'b', label: 'pictures/Summer' },
    ...changed,
  });
let lists: Record<string, Job[]>;
let media: unknown;

beforeEach(() => {
  lists = {
    now: [
      photo('a', 'running', {
        progress: { stage: 'upscaling', frames_done: 1, frames_total: 4, fps: null, left_s: 12 },
      }),
    ],
    waiting: [photo('b', 'queued')],
  };
  answer('GET /jobs', ({ params }) => {
    media = params.media;
    return page(lists[String(params.view)]);
  });
  answer('GET /batches', () => page([VIDEOS, batch()]));
});

const strip = () => render(QueueStrip, { media: 'photo' });

describe('the strip of the queue', () => {
  it('shows how far the photos are, and nothing of the videos', async () => {
    strip();
    const bar = await screen.findByRole('progressbar', { name: 'pictures/Summer' });
    expect(media).toBe('photo');
    expect(bar).toHaveValue(4);
    expect(bar).toHaveAttribute('max', '8');
    expect(screen.getByText('4 of 8 done')).toBeVisible();
    expect(screen.getByText('a.jpg: Upscaling, 25%, 0:12 left')).toBeVisible();
    expect(screen.queryByText('tv/Show')).toBeNull();
  });

  it('says why nothing starts, and about how long it takes', async () => {
    lists.now = [];
    const hold = 'less than 10 GB is free for finished files';
    answer('GET /queue', () => ({ ...QUEUE, hold, waiting: 1, waiting_s: 600 }));
    strip();
    expect(await screen.findByText(/less than 10 GB is free/)).toBeVisible();
    expect(screen.getByText(/about 10 min/)).toBeVisible();
  });

  it('says what a card is waited for', async () => {
    lists.now = [];
    lists.waiting = [photo('b', 'queued', { waits_for: 'card 1 is switched off' })];
    strip();
    expect(await screen.findByText('Waiting: card 1 is switched off.')).toBeVisible();
  });

  it('stays when they are finished, with what failed, and leads to the results', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      strip();
      await screen.findByText('4 of 8 done');
      lists = { now: [], waiting: [] };
      answer('GET /batches', () => page([batch({ queued: 0, running: 0, done: 7, failed: 1 })]));
      await vi.advanceTimersByTimeAsync(3500);
      expect(await screen.findByText('7 of 8 done, 1 failed')).toBeVisible();
      expect(screen.queryByRole('button', { name: /^Cancel/ })).toBeNull();
      expect(screen.getByRole('link', { name: 'See the results' })).toHaveAttribute(
        'href',
        '/photos?view=results'
      );
    } finally {
      vi.useRealTimers();
    }
  });

  it('cancels the rest only after asking', async () => {
    answer('POST /batches/b/cancel', () => batch({ queued: 0, running: 0, cancelled: 4 }));
    strip();
    await userEvent.click(await screen.findByRole('button', { name: 'Cancel the rest' }));
    expect(changes).toEqual([]);
    const dialog = within(screen.getByRole('dialog', { name: 'Cancel pictures/Summer?' }));
    await userEvent.click(dialog.getByRole('button', { name: 'Cancel them' }));
    await waitFor(() => expect(changes).toEqual([['POST /batches/b/cancel', undefined]]));
  });

  it('is not there while nothing of this medium was queued', async () => {
    lists = { now: [], waiting: [] };
    answer('GET /batches', () => page([VIDEOS]));
    const { container } = strip();
    await vi.waitFor(() => expect(media).toBe('photo'));
    expect(container.querySelector('section')).toBeNull();
  });

  it('has those that finished before the page was opened, and downloads all of one', async () => {
    lists = { now: [], waiting: [] };
    const done = batch({ queued: 0, running: 0, done: 8 });
    answer('GET /batches', () => page([VIDEOS, done, batch({ ...done, id: 'c', done: 0 })]));
    answer('GET /batches/b/files', () => ({ files: 7, bytes: 9e6, missing: 1 }));
    const saved: string[] = [];
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (
      this: HTMLAnchorElement
    ) {
      saved.push(this.getAttribute('href')!);
    });
    strip();
    await userEvent.click(await screen.findByText('Finished before: 1'));
    const button = screen.getByRole('button', { name: 'Download all' });
    await userEvent.click(button);
    await waitFor(() => expect(saved).toEqual(['/api/batches/b/archive']));
    // Refused: nothing is saved, and the reason is told.
    answer('GET /batches/b/files', () => refuse(503, 'two batches are being downloaded already'));
    await waitFor(() => expect(button).toBeEnabled());
    await userEvent.click(button);
    await waitFor(() => expect(toast.items.at(-1)?.text).toMatch(/two batches/));
    expect(saved).toHaveLength(1);
    click.mockRestore();
  });
});
