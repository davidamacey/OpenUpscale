import { render, screen, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import QueueForm from '#lib/components/media/QueueForm.svelte';
import type { Batch, Job, QueuePlan } from '#lib/api/types.js';
import QueuePage from '../routes/queue/+page.svelte';
import { openAt } from './navigation.svelte';
import { systemStore } from '#lib/stores/system.svelte.js';
import {
  answer,
  changes,
  ENGINES,
  gpu,
  job,
  page,
  PRESETS,
  QUEUE,
  refuse,
  SYSTEM,
  WRITTEN,
} from './server';

vi.mock('$app/state', () => import('./navigation.svelte'));
vi.mock('$app/navigation', () => import('./navigation.svelte'));

const form = (folder: boolean, presets = PRESETS, root = 'tv') =>
  render(QueueForm, { root, path: 'Show', folder, lines: 288, engines: ENGINES, presets });
const preset = () => screen.getByLabelText('What is it?');
const queue = () => userEvent.click(screen.getByRole('button', { name: 'Queue' }));
const batch = (number: number, changed: Partial<Batch> = {}): Batch => ({
  id: 'b',
  label: 'tv/Show',
  media: 'video',
  created_at: '2026-12-26T10:00:00Z',
  queued: number,
  running: 0,
  done: 0,
  failed: 0,
  cancelled: 0,
  ...changed,
});
const queued = (number: number) => ({
  batch: batch(number),
  already: 0,
  finished: 0,
  hd: 0,
  skipped: 0,
  too_long: 0,
});
const plan = (changed: Partial<QueuePlan>): QueuePlan => ({
  label: 'tv/Show',
  new: 2,
  already: 0,
  finished: 0,
  hd: 0,
  unmeasured: 0,
  skipped: 0,
  too_long: 0,
  ...changed,
});
const asked = {
  root: 'tv',
  path: 'Show',
  scope: 'path',
  needed_only: false,
  overrides: {},
  on_existing: 'skip',
  card: null,
};

describe('queueing', () => {
  it('queues a whole folder only after a confirmation', async () => {
    answer('POST /jobs/plan', () => plan({ new: 21, finished: 3, hd: 1, unmeasured: 2 }));
    answer('POST /jobs', () => queued(21));
    form(true);
    await queue();
    const dialog = within(screen.getByRole('dialog', { name: 'Queue tv/Show?' }));
    expect(await dialog.findByText('21 videos will be queued.')).toBeVisible();
    expect(dialog.getAllByRole('listitem').map((item) => item.textContent)).toEqual([
      '3 have an upscale already',
      '1 is HD already',
    ]);
    expect(dialog.getByText(/^2 of them have not been measured yet/)).toBeVisible();
    const body = { ...asked, needed_only: true, preset_id: 'live-action' };
    expect(changes).toEqual([['POST /jobs/plan', body]]);
    await userEvent.click(dialog.getByRole('button', { name: 'Queue 21 videos' }));
    expect(changes.slice(1)).toEqual([['POST /jobs', body]]);
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('queues the season or show of a video', async () => {
    answer('POST /jobs/plan', () => plan({ label: 'Sample Programme, season 7' }));
    answer('POST /jobs', () => queued(2));
    const video = { root: 'tv', path: 'Show/a.mkv', engines: ENGINES, presets: PRESETS };
    render(QueueForm, { ...video, show: 'Sample Programme', season: 7 });
    expect(screen.queryByRole('checkbox', { name: /^Only videos/ })).toBeNull();
    const what = screen.getByLabelText('What to queue');
    await userEvent.selectOptions(what, 'All of Sample Programme');
    await userEvent.selectOptions(what, 'Sample Programme, season 7');
    await userEvent.click(screen.getByRole('checkbox', { name: /^Only videos/ }));
    await queue();
    await userEvent.click(await screen.findByRole('button', { name: 'Queue 2 videos' }));
    const body = { ...asked, path: 'Show/a.mkv', preset_id: 'live-action' };
    const whole = { ...body, scope: 'season' };
    expect(changes).toEqual([
      ['POST /jobs/plan', whole],
      ['POST /jobs', whole],
    ]);
  });

  it('offers no season where none is known', () => {
    const video = { root: 'tv', path: 'Show/a.mkv', engines: ENGINES, presets: PRESETS };
    render(QueueForm, { ...video, show: 'Sample Programme', season: null });
    const choices = screen.getByLabelText<HTMLSelectElement>('What to queue').options;
    expect([...choices].map((choice) => choice.text)).toEqual([
      'This video',
      'All of Sample Programme',
    ]);
  });

  it('queues nothing when no video needs it, or when the counts do not come', async () => {
    answer('POST /jobs/plan', () => refuse(400, 'more than 2000 videos'));
    form(true);
    await queue();
    expect(await screen.findByRole('alert')).toHaveTextContent('more than 2000 videos');
    expect(screen.queryByRole('button', { name: /^Queue \d/ })).toBeNull();
    answer('POST /jobs/plan', () => plan({ new: 0, already: 2 }));
    await userEvent.click(screen.getByRole('button', { name: 'Retry' }));
    expect(await screen.findByText('No video is left to queue.')).toBeVisible();
    expect(screen.getByText('2 are in the queue already')).toBeVisible();
    expect(screen.queryByRole('button', { name: /^Queue \d/ })).toBeNull();
  });

  it('says what will happen and on what ground, and remembers the preset per folder', async () => {
    const { unmount } = form(false);
    expect(preset()).toHaveValue('live-action');
    expect(screen.getByText('Suggested, not judged yet')).toBeVisible();
    await userEvent.selectOptions(preset(), 'Plain-resize');
    expect(screen.getByText(/Engine lanczos to 1080p/)).toBeVisible();
    unmount();
    form(false);
    expect(preset()).toHaveValue('plain-resize');
  });

  it('sends only what differs from the preset, and drops a depth the codec lacks', async () => {
    answer('POST /jobs', () => queued(1));
    answer('POST /presets/live-action/summary', () => ({ summary: 'H.264 in MKV' }));
    form(false);
    await userEvent.click(screen.getByText('Change settings'));
    await userEvent.selectOptions(screen.getByLabelText('Quality'), 'best');
    await userEvent.click(screen.getByText('More file options'));
    await userEvent.selectOptions(screen.getByLabelText('Bit depth'), '10');
    await userEvent.selectOptions(screen.getByLabelText('Codec'), 'h264');
    expect(screen.getByLabelText('Bit depth')).toHaveValue('8');
    expect(screen.getByRole('option', { name: '10 (not with H264)' })).toBeDisabled();
    expect(screen.getByRole('option', { name: 'Av1 (no encoder)' })).toBeDisabled();
    expect(await screen.findByText(/with your changes/)).toBeVisible();
    await queue();
    const output_settings = { ...WRITTEN, quality: 'best', codec: 'h264' };
    expect(changes).toEqual([
      ['POST /jobs', { ...asked, preset_id: 'live-action', overrides: { output_settings } }],
    ]);
  });

  it('corrects the shape of a file that has it wrong', async () => {
    answer('POST /jobs', () => queued(1));
    form(false);
    await userEvent.click(screen.getByText('Change settings'));
    await userEvent.selectOptions(screen.getByLabelText('Picture shape'), '4:3');
    await queue();
    const overrides = { aspect: '4:3' };
    expect(changes).toEqual([['POST /jobs', { ...asked, preset_id: 'live-action', overrides }]]);
  });

  it('cleans up only what is ticked, whatever the order', async () => {
    answer('POST /jobs', () => queued(1));
    form(false);
    await userEvent.click(screen.getByText('Change settings'));
    const box = (name: string) => screen.getByRole('checkbox', { name });
    expect(box('Deblock')).not.toBeChecked();
    for (const name of ['Grain', 'Dehalo', 'Deblock', 'Dehalo']) await userEvent.click(box(name));
    await queue();
    const overrides = { cleanup: ['deblock', 'grain'] };
    expect(changes).toEqual([['POST /jobs', { ...asked, preset_id: 'live-action', overrides }]]);
  });

  it('suggests settings with the reason, and uses them only when told', async () => {
    const suggestion = { preset_id: 'film', cleanup: ['deblock'], reasons: ['Blocks stand out.'] };
    let looks = 0;
    answer('POST /media/scan', () => ({ status: 'queued', note: null, suggestion: null }));
    answer('GET /media/scan', () =>
      looks++ ? { status: 'done', note: null, suggestion } : { status: 'idle' }
    );
    form(false);
    await userEvent.click(await screen.findByRole('button', { name: 'Suggest settings' }));
    expect(await screen.findByText('Blocks stand out.')).toBeVisible();
    expect(screen.getByText('Film, with deblock')).toBeVisible();
    expect(preset()).toHaveValue('live-action');
    await userEvent.click(screen.getByRole('button', { name: 'Use these' }));
    expect(preset()).toHaveValue('film');
    expect(localStorage.length).toBe(0);
    await userEvent.click(screen.getByText('Change settings'));
    expect(screen.getByRole('checkbox', { name: 'Deblock' })).toBeChecked();
    expect(changes).toEqual([['POST /media/scan', { root: 'tv', path: 'Show' }]]);
  });

  it('says when a video could not be measured, and does not measure folders', async () => {
    answer('GET /media/scan', () => ({ status: 'failed', note: 'no video', suggestion: null }));
    const { unmount } = form(false);
    expect(await screen.findByText('no video')).toBeVisible();
    expect(screen.getByRole('button', { name: 'Suggest settings' })).toBeEnabled();
    unmount();
    form(true);
    expect(screen.queryByRole('button', { name: 'Suggest settings' })).toBeNull();
  });

  it('offers a card only where there is a choice', async () => {
    systemStore.data = SYSTEM;
    form(false);
    expect(screen.queryByLabelText('Graphics card')).toBeNull();
    systemStore.data = { ...SYSTEM, gpus: [gpu(0), gpu(2)] };
    answer('POST /jobs', () => queued(1));
    await userEvent.click(screen.getByText('Change settings'));
    await userEvent.selectOptions(await screen.findByLabelText('Graphics card'), '2');
    await queue();
    expect(changes).toEqual([['POST /jobs', { ...asked, preset_id: 'live-action', card: 2 }]]);
  });

  it('warns of a missing model and of a small picture', async () => {
    form(false, PRESETS, 'home');
    expect(screen.getByText(/Engine vsr is not downloaded/)).toBeVisible();
    expect(screen.getByRole('button', { name: 'Queue' })).toBeDisabled();
    await userEvent.selectOptions(preset(), 'Film');
    expect(screen.getByText(/has 288 lines and Engine span is advised from 360/)).toBeVisible();
    await userEvent.selectOptions(preset(), 'Plain-resize');
    expect(screen.queryByText(/lines/)).toBeNull();
  });

  it('saves the settings as a preset, and changes and deletes that one only', async () => {
    const mine = { ...PRESETS[0], id: 'm', name: 'Mine', built_in: false, height: 720, roots: [] };
    answer('POST /presets', () => mine);
    answer('PUT /presets/m', () => ({ ...mine, height: 480 }));
    answer('DELETE /presets/m', () => null);
    form(false);
    await userEvent.click(screen.getByText('Change settings'));
    expect(screen.queryByRole('button', { name: 'Delete preset' })).toBeNull();
    await userEvent.selectOptions(screen.getByLabelText('Output height'), '720');
    await userEvent.click(screen.getByRole('button', { name: 'Save as preset' }));
    await userEvent.type(screen.getByLabelText('Name'), 'Mine');
    await userEvent.click(screen.getByRole('button', { name: 'Save' }));
    const body = {
      name: 'Mine',
      source_kind: 'live-action',
      engine: null,
      height: 720,
      motion: 'auto',
      aspect: 'source',
      cleanup: [],
      output_settings: WRITTEN,
    };
    expect(changes).toEqual([['POST /presets', body]]);
    await vi.waitFor(() => expect(preset()).toHaveValue('m'));
    await userEvent.selectOptions(screen.getByLabelText('Output height'), '480');
    await userEvent.click(screen.getByRole('button', { name: 'Save changes' }));
    expect(changes[1]).toEqual(['PUT /presets/m', { ...body, height: 480 }]);
    await vi.waitFor(() =>
      expect(screen.getByRole('button', { name: 'Save changes' })).toBeDisabled()
    );
    await userEvent.click(screen.getByRole('button', { name: 'Delete preset' }));
    await userEvent.click(screen.getByRole('button', { name: 'Delete' }));
    await vi.waitFor(() => expect(preset()).toHaveValue('live-action'));
    expect(screen.queryByRole('option', { name: 'Mine' })).toBeNull();
  });
});

describe('the Queue page', () => {
  it('leaves no job out when more than a page was queued at once', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      const all = Array.from({ length: 5 }, (_, i) => job(`old-${i}`));
      answer('GET /jobs', ({ params }) => {
        const start = Number(params.cursor ?? 0);
        const next = start + 25;
        return page(all.slice(start, next), next < all.length ? String(next) : null);
      });
      openAt('/queue?status=done');
      render(QueuePage);
      expect(await screen.findAllByRole('article')).toHaveLength(5);
      all.unshift(...Array.from({ length: 40 }, (_, i) => job(`new-${i}`)));
      await vi.advanceTimersByTimeAsync(3500);
      expect(screen.getAllByRole('article')).toHaveLength(25);
      const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
      await user.click(screen.getByRole('button', { name: 'Load more' }));
      expect(await screen.findByText('old-4.mkv')).toBeVisible();
      expect(screen.getAllByRole('heading', { level: 3 }).map((h) => h.textContent)).toEqual(
        all.map((j) => j.source)
      );
    } finally {
      vi.useRealTimers();
    }
  });

  /** What the lists of the page get, by view. */
  const views = (now: Job[], waiting: Job[], finished: Job[] = [], state = {}) => {
    const lists = { now, waiting, finished };
    answer('GET /jobs', ({ params }) => page(lists[params.view as keyof typeof lists]));
    answer('GET /queue', () => ({ ...QUEUE, waiting: waiting.length, waiting_s: 7800, ...state }));
    openAt('/queue');
    render(QueuePage);
  };
  const names = () => screen.getAllByRole('heading', { level: 3 }).map((h) => h.textContent.trim());
  const press = (name: string) => userEvent.click(screen.getByRole('button', { name }));

  it('shows what runs, what waits in its order with its batch, and what became of the rest', async () => {
    const together = { batch: { id: 'b', label: 'tv/Show' } };
    const progress = { stage: 'upscaling' as const, frames_done: 250, frames_total: 1000, fps: 25 };
    answer('GET /batches', () => page([batch(2, { done: 3, failed: 1 })]));
    views(
      [
        job('runs', 'running', {
          aspect: '16:9',
          cleanup: ['deblock', 'grain'],
          runs_on: 2,
          progress: { ...progress, left_s: 30 },
        }),
      ],
      [
        job('w1', 'queued', { ...together, card: 1, waits_for: 'card 1 is switched off' }),
        job('w2', 'queued', together),
      ],
      [
        job('ok', 'done', { output: 'tv/ok.mkv', output_bytes: 2e9 }),
        job('bad', 'failed', { note: 'the disk is full' }),
      ]
    );
    expect(await screen.findByText(/frame 250 of 1000/)).toHaveTextContent(
      'Upscaling, frame 250 of 1000 at 25.0 fps, 0:30 left'
    );
    expect(screen.getByRole('progressbar', { name: 'Progress of runs.mkv' })).toBeVisible();
    expect(screen.getByText('16:9')).toBeVisible();
    expect(screen.getByText('Deblock, Grain')).toBeVisible();
    expect(screen.getByText('On card 2')).toBeVisible();
    expect(screen.getByText('Only card 1')).toBeVisible();
    expect(screen.getByText('Waiting: card 1 is switched off.')).toBeVisible();
    expect(screen.getByText('Waiting: 2, about 2 h 10 min')).toBeVisible();
    expect(names()).toEqual([
      'runs.mkv',
      'tv/Show: 2 waiting, 3 done, 1 failed',
      'w1.mkv',
      'w2.mkv',
      'ok.mkv',
      'bad.mkv',
    ]);
    expect(screen.getByText(/2.00 GB/)).toBeVisible();
    expect(screen.getByText('the disk is full')).toBeVisible();
    expect(document.title).toContain('2 waiting');
  });

  it('moves, tries again, pauses, and cancels a whole batch after asking', async () => {
    answer('GET /batches', () => page([batch(2)]));
    answer('POST /jobs/w1/move', () => job('w1', 'queued'));
    answer('POST /jobs/bad/retry', () => refuse(409, 'the job is still being stopped'));
    answer('PUT /queue', () => QUEUE);
    answer('POST /batches/b/cancel', () => batch(0));
    views(
      [],
      [job('w1', 'queued', { batch: { id: 'b', label: 'tv/Show' } })],
      [job('bad', 'failed')]
    );
    await userEvent.click(await screen.findByRole('button', { name: 'Move to top' }));
    await press('Try again');
    await press('Pause after this file');
    await press('Cancel all of these');
    expect(changes.map(([where]) => where)).not.toContain('POST /batches/b/cancel');
    // Two buttons that both say Cancel would be a trap.
    expect(screen.getByRole('button', { name: 'Keep them' })).toBeVisible();
    await press('Cancel them');
    expect(changes).toEqual([
      ['POST /jobs/w1/move', { to: 'top' }],
      ['POST /jobs/bad/retry', undefined],
      ['PUT /queue', { paused: true }],
      ['POST /batches/b/cancel', undefined],
    ]);
  });

  it('shows photos in their own words, with the way to the comparison', async () => {
    const photo = {
      media: 'photo' as const,
      height: null,
      motion: null,
      output_settings: null,
      scale: 4 as const,
      photo_settings: { format: 'png' as const, quality: 95, clean: null, location: true },
      output: 'pictures/a.png',
    };
    views([], [], [job('a', 'done', photo)]);
    const card = within(
      (await screen.findByRole('heading', { name: 'a.mkv' })).closest('article')!
    );
    expect(card.getByText('4x')).toBeVisible();
    expect(card.queryByText(/null|\dp$/)).toBeNull();
    expect(card.queryByRole('button', { name: 'Check the result' })).toBeNull();
    expect(card.getByRole('link', { name: 'Before and after' })).toHaveAttribute(
      'href',
      '/photos/results/a'
    );
  });

  it('shows only photos when asked', async () => {
    let asked: object = {};
    answer('GET /jobs', ({ params }) => {
      asked = params;
      return page([]);
    });
    openAt('/queue');
    render(QueuePage);
    await userEvent.selectOptions(await screen.findByLabelText('Videos or photos'), 'Photos');
    await vi.waitFor(() => expect(asked).toMatchObject({ media: 'photo' }));
  });

  it('names a preset once when it is called like its model', async () => {
    views([], [job('w1', 'queued', { preset: 'Engine span', engine: 'span' })], []);
    expect(await screen.findAllByText('Engine span')).toHaveLength(1);
  });

  it('asks for a log only when it is opened', async () => {
    answer('GET /jobs/ok', () => job('ok', 'done', { log: 'motion: ivtc' }));
    views([], [], [job('ok')]);
    await userEvent.click(await screen.findByRole('button', { name: 'Show log' }));
    expect(await screen.findByText('motion: ivtc')).toBeVisible();
  });

  it('says why nothing starts', async () => {
    const held = { paused: true, hold: 'the queue is paused' };
    views([], [job('w1', 'queued')], [], held);
    expect(await screen.findByText(/the queue is paused/)).toBeVisible();
    expect(screen.getByRole('button', { name: 'Resume the queue' })).toBeVisible();
  });
});

describe('the queue page', () => {
  it('says that photos can run beside a video', () => {
    render(QueuePage);
    expect(screen.getByText(/one video at a time/)).toHaveTextContent('Photos can run beside it');
  });
});
