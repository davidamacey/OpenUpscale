import { render, screen, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import ClipForm from '#lib/components/media/ClipForm.svelte';
import type { MediaEntry } from '#lib/api/types.js';
import { basket } from '#lib/stores/basket.svelte.js';
import VideosPage from '../routes/videos/+page.svelte';
import { openAt } from './navigation.svelte';
import { answer, changes, ENGINES, engine, job, page, QUEUE } from './server';
import { screenSize } from './setup';

vi.mock('$app/state', () => import('./navigation.svelte'));
vi.mock('$app/navigation', () => import('./navigation.svelte'));

const file: MediaEntry = {
  name: 'pilot.mkv',
  path: 'Show/pilot.mkv',
  is_dir: false,
  size_bytes: 1e9,
  thumb_url: null,
  title: null,
  subtitle: null,
  summary: null,
  poster: false,
};

beforeEach(() => {
  openAt('/videos');
  basket.clear();
  answer('GET /media/roots', () => ['tv']);
  answer('GET /media/browse', () => page([file]));
  answer('GET /media/info', () => ({
    width: 640,
    height: 480,
    sample_aspect_ratio: '1:1',
    duration_s: 30,
    video_codec: 'h264',
    frame_rate: '25/1',
    audio_codecs: [],
  }));
});

const pick = async () => {
  render(VideosPage);
  const card = await screen.findByRole('button', { name: /pilot\.mkv/ });
  await userEvent.click(card);
  return card;
};

describe('choosing a video', () => {
  it('opens the details over the list on a phone, and gives the focus back', async () => {
    screenSize.width = 390;
    const card = await pick();
    const details = within(screen.getByRole('dialog', { name: 'pilot.mkv' }));
    expect(await details.findByText('640 x 480, pixel shape 1:1')).toBeVisible();
    await userEvent.click(details.getByRole('button', { name: 'Close' }));
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(card).toHaveFocus();
  });

  it('shows them beside the list on a wide screen', async () => {
    await pick();
    expect(await screen.findByText('640 x 480, pixel shape 1:1')).toBeVisible();
    expect(screen.queryByRole('dialog')).toBeNull();
  });
});

describe('the steps of a video', () => {
  const step = (name: string) => within(screen.getByRole('region', { name }));

  it('go from the options over a preview to the queue', async () => {
    answer('POST /jobs', () => ({ batch: null, already: 1, finished: 0, hd: 0, skipped: 0 }));
    await pick();
    expect(await screen.findByLabelText('What is it?')).toBeVisible();
    expect(step('Options').getByLabelText('What is it?')).toBeVisible();
    expect(step('Preview').getByText('Add an excerpt to a blind round')).toBeVisible();
    await userEvent.click(step('Queue').getByRole('button', { name: 'Queue' }));
    expect(changes.map(([where]) => where)).toEqual(['POST /jobs']);
  });

  it('names the chosen model in the summary', async () => {
    answer('POST /presets/live-action/summary', ({ body }) => ({
      summary: `Engine ${(body as { engine: string }).engine} to 1080p`,
    }));
    await pick();
    await userEvent.click(await screen.findByText('Change settings'));
    await userEvent.selectOptions(screen.getByLabelText('Model'), 'lanczos');
    expect(await screen.findByText(/Engine lanczos to 1080p, with your changes/)).toBeVisible();
    expect(screen.queryByText(/Engine span to 1080p/)).toBeNull();
  });

  it('downloads a missing model in place', async () => {
    const missing = { state: 'missing' as const, installed: false };
    answer('GET /engines', () => ENGINES.map((one) => ({ ...one, ...missing })));
    answer('POST /engines/span/download', () => engine('span', { state: 'ready' }));
    await pick();
    const queue = () => screen.getByRole('button', { name: 'Queue' });
    const download = await screen.findByRole('button', { name: /^Download \(/ });
    expect(queue()).toBeDisabled();
    await userEvent.click(download);
    await vi.waitFor(() => expect(queue()).toBeEnabled());
  });

  it('offers only models that enlarge videos', async () => {
    const photos = engine('webphoto', { media: ['photo'] });
    answer('GET /engines', () => [...ENGINES, photos]);
    await pick();
    await userEvent.click(await screen.findByText('Change settings'));
    const models = [...screen.getByLabelText<HTMLSelectElement>('Model').options];
    expect(models.map((one) => one.value)).toContain('span');
    expect(models.map((one) => one.value)).not.toContain('webphoto');
  });

  it('take a whole folder too, on a phone from the bar at the bottom', async () => {
    screenSize.width = 390;
    render(VideosPage);
    const bar = within(await screen.findByRole('region', { name: 'Chosen videos' }));
    expect(bar.getByText('Every video in tv')).toBeVisible();
    await userEvent.click(bar.getByRole('button', { name: 'Continue' }));
    const drawer = within(screen.getByRole('dialog', { name: 'Every video in tv' }));
    expect(drawer.getByRole('checkbox', { name: /^Only videos/ })).toBeChecked();
    expect(drawer.getByText('Select one video to try the settings on it first.')).toBeVisible();
  });

  it('end in the results of videos', async () => {
    openAt('/videos?view=results');
    let asked: object = {};
    answer('GET /queue', () => QUEUE);
    answer('GET /jobs', ({ params }) => {
      if (params.view !== 'finished') return page([]);
      asked = params;
      return page([job('pilot', 'done', { output: 'tv/pilot.mkv' })]);
    });
    render(VideosPage);
    expect(await screen.findByRole('button', { name: 'Check the result' })).toBeVisible();
    expect(asked).toMatchObject({ media: 'video', view: 'finished' });
    expect(screen.queryByRole('search')).toBeNull();
  });
});

describe('picking an excerpt', () => {
  const start = () => screen.getByLabelText('Start (m:ss)');
  const add = () => screen.getByRole('button', { name: 'Add to blind round' });
  const setStart = async (value: string) => {
    await userEvent.clear(start());
    await userEvent.type(start(), value);
  };

  it('keeps it for the next round over a reload', async () => {
    render(ClipForm, { root: 'tv', path: file.path, duration: 30 });
    await userEvent.click(add());
    vi.resetModules();
    const reloaded = await import('#lib/stores/basket.svelte.js');
    expect(reloaded.basket).not.toBe(basket);
    expect(reloaded.basket.clips).toEqual([
      { root: 'tv', path: file.path, start_s: 0, seconds: 20 },
    ]);
  });

  it('never runs past the end of the video', async () => {
    render(ClipForm, { root: 'tv', path: file.path, duration: 30 });
    await setStart('0:20');
    expect(screen.getByText('Only 10 s are left after that start.')).toBeVisible();
    expect(add()).toBeDisabled();
    await userEvent.clear(screen.getByLabelText(/^Length/));
    await userEvent.type(screen.getByLabelText(/^Length/), '10');
    await userEvent.click(add());
    expect(basket.clips).toEqual([{ root: 'tv', path: file.path, start_s: 20, seconds: 10 }]);

    await setStart('0:29');
    expect(
      screen.getByText('Give a start at least 2 s before the end of the video.')
    ).toBeVisible();
    expect(add()).toBeDisabled();
  });
});
