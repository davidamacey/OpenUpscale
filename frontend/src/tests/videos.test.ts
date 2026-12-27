import { render, screen, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import ClipForm from '#lib/components/media/ClipForm.svelte';
import type { MediaEntry } from '#lib/api/types.js';
import { basket } from '#lib/stores/basket.svelte.js';
import VideosPage from '../routes/videos/+page.svelte';
import { answer, page } from './server';
import { screenSize } from './setup';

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
