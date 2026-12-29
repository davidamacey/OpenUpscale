import { render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import ResultView from '#lib/components/results/ResultView.svelte';
import { photoWork } from '#lib/stores/photoWork.svelte.js';
import type { Job } from '#lib/api/types.js';
import PhotosPage from '../routes/photos/+page.svelte';
import { openAt, visits } from './navigation.svelte';
import { answer, job, page, PHOTO_ENGINES, PHOTO_INFO, refuse } from './server';

vi.mock('$app/state', () => import('./navigation.svelte'));
vi.mock('$app/navigation', () => import('./navigation.svelte'));

const settings = { format: 'png' as const, quality: 95, clean: null, location: true };
const photo = (id: string, status: Job['status'], changed: Partial<Job> = {}) =>
  job(id, status, {
    media: 'photo',
    source: `pictures/Summer/${id}.jpg`,
    preset: null,
    engine: 'webphoto',
    height: null,
    motion: null,
    output_settings: null,
    scale: 2,
    photo_settings: settings,
    ...changed,
  });
const done = photo('a', 'done', { output: 'pictures/Summer/a.png', output_bytes: 12e6 });
const image = (name: string) => screen.getByRole('img', { name, hidden: true });

beforeEach(() => {
  openAt('/photos?view=results');
  answer('GET /engines', () => PHOTO_ENGINES);
  answer('GET /media/roots', () => ['pictures']);
  answer('GET /photos/browse', () => ({ ...page([]), others: 0 }));
  answer('GET /photos/info', () => PHOTO_INFO);
});

describe('the results of photos', () => {
  it('shows each finished photo, and why one failed with a way to try again', async () => {
    let asked: object = {};
    answer('GET /jobs', ({ params }) => {
      if (params.view !== 'finished') return page([]);
      asked = params;
      return page([done, photo('bad', 'failed', { note: 'the card ran out of memory' })]);
    });
    answer('POST /jobs/bad/retry', () => photo('bad', 'queued'));
    render(PhotosPage);
    const link = await screen.findByRole('link', { name: /a\.jpg/ });
    expect(link).toHaveAttribute('href', '/photos/results/a');
    expect(link).toHaveTextContent('2x');
    expect(link).toHaveTextContent('12.0 MB');
    expect(asked).toMatchObject({ media: 'photo', view: 'finished' });
    expect(screen.getByText('the card ran out of memory')).toBeVisible();
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }));
    await waitFor(() => expect(screen.queryByText('the card ran out of memory')).toBeNull());
  });

  it('says that there is nothing yet', async () => {
    render(PhotosPage);
    expect(await screen.findByText('No finished photos yet')).toBeVisible();
  });
});

describe('one finished photo', () => {
  const open = async () => {
    answer('GET /jobs/a', () => done);
    render(ResultView, { id: 'a' });
    await screen.findByRole('heading', { name: 'a.jpg' });
  };

  it('compares it with its source, whole and in a part at true size', async () => {
    await open();
    expect(image('Upscaled')).toHaveAttribute('src', '/api/jobs/a/picture?of=result');
    expect(image('Original')).toHaveAttribute('src', '/api/jobs/a/picture?of=source');
    // The whole photo is a smaller copy: nothing may be said of its pixels.
    expect(screen.queryByRole('button', { name: 'True pixels' })).toBeNull();
    expect(screen.queryByRole('checkbox', { name: 'Original in its own size' })).toBeNull();
    await userEvent.click(await screen.findByRole('radio', { name: 'A part at true size' }));
    expect(screen.getByRole('button', { name: 'True pixels' })).toBeVisible();
    const area = '1488,988,1024,1024';
    await waitFor(() =>
      expect(image('Upscaled')).toHaveAttribute('src', `/api/jobs/a/picture?of=result&area=${area}`)
    );
    expect(image('Original')).toHaveAttribute('src', `/api/jobs/a/picture?of=source&area=${area}`);
  });

  it('still shows the whole photo when the source is gone', async () => {
    answer('GET /photos/info', () => refuse(404, 'not found'));
    await open();
    expect(image('Upscaled')).toBeInTheDocument();
    expect(screen.queryByRole('radio', { name: 'A part at true size' })).toBeNull();
  });

  it('starts again with the same settings to change', async () => {
    await open();
    await userEvent.click(screen.getByRole('button', { name: 'Again with other settings' }));
    expect(visits.map(([to]) => to)).toEqual(['/photos']);
    expect(photoWork.recipe).toMatchObject({ scale: 2, engine: 'webphoto', settings });
    expect(photoWork.chosen.map(({ root, entry }) => [root, entry.path])).toEqual([
      ['pictures', 'Summer/a.jpg'],
    ]);
  });

  it('says so when it is not finished', async () => {
    answer('GET /jobs/a', () => photo('a', 'running'));
    render(ResultView, { id: 'a' });
    expect(await screen.findByText('Not finished yet')).toBeVisible();
    expect(within(document.body).queryByRole('img')).toBeNull();
  });
});
