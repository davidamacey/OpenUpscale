import { cleanup, render, screen, waitFor } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { MediaHit } from '#lib/api/types.js';
import JudgePage from '../routes/judge/+page.svelte';
import QueuePage from '../routes/queue/+page.svelte';
import VideosPage from '../routes/videos/+page.svelte';
import { openAt, page as address, visits } from './navigation.svelte';
import { answer, changes, job, page, readyRound, refuse } from './server';

vi.mock('$app/state', () => import('./navigation.svelte'));
vi.mock('$app/navigation', () => import('./navigation.svelte'));

const hit = (name: string, changed: Partial<MediaHit> = {}): MediaHit => ({
  id: name,
  root: 'tv',
  name: `${name}.mkv`,
  path: `Show/${name}.mkv`,
  is_dir: false,
  size_bytes: 1e9,
  thumb_url: null,
  title: name,
  subtitle: 'S7 E3',
  summary: null,
  poster: false,
  show: 'Sample Programme',
  season: 7,
  height: 480,
  upscaled: false,
  ...changed,
});

/** What the server was asked, without the size of a page. */
let asked: Record<string, unknown>[] = [];
const searches = (hits: () => MediaHit[]) =>
  answer('GET /media/search', ({ params }) => {
    asked.push(Object.fromEntries(Object.entries(params).filter(([name]) => name !== 'limit')));
    return page(hits());
  });

beforeEach(() => {
  openAt('/videos');
  asked = [];
  answer('GET /media/roots', () => ['tv', 'movies']);
  answer('GET /media/browse', () => page([]));
  answer('GET /media/index', () => ({ status: 'done', log: '4607 videos' }));
  answer('GET /media/info', () => refuse(400, 'not read here'));
});

const box = () => screen.findByRole<HTMLInputElement>('searchbox');

describe('searching the videos', () => {
  it('asks once for what was typed, and keeps it in the address', async () => {
    searches(() => [hit('First Story')]);
    render(VideosPage);
    await userEvent.type(await box(), 'first story');
    const card = await screen.findByRole('button', { name: /First Story/ });
    expect(card).toHaveTextContent('S7 E3, 480p, Sample Programme');
    expect(asked).toEqual([{ q: 'first story', cursor: null }]);
    // The history keeps one entry for the page, not one for each search.
    expect(visits).toEqual([['/videos?q=first+story', { replace: true, reset: false }]]);
  });

  it('opens with the search of the address', async () => {
    openAt('/videos?q=feud&resolution=sd&upscaled=false');
    searches(() => [hit('Feud')]);
    render(VideosPage);
    await screen.findByRole('button', { name: /Feud/ });
    expect(await box()).toHaveValue('feud');
    expect(screen.getByLabelText('Resolution')).toHaveValue('sd');
    expect(screen.getByLabelText('Upscales')).toHaveValue('false');
    expect(asked).toEqual([{ q: 'feud', resolution: 'sd', upscaled: 'false', cursor: null }]);
  });

  it('ignores a filter in the address that does not exist', async () => {
    openAt('/videos?resolution=tiny');
    searches(() => []);
    render(VideosPage);
    expect(await screen.findByLabelText('Resolution')).toHaveValue('');
    expect(asked).toEqual([]);
  });

  it('is reached with a slash, searches with Enter and is left with Escape', async () => {
    searches(() => [hit('Feud')]);
    render(VideosPage);
    const input = await box();
    await userEvent.keyboard('/');
    expect(input).toHaveFocus();
    await userEvent.keyboard('f/x{Enter}');
    expect(input).toHaveValue('f/x');
    expect(address.url.search).toBe('?q=f%2Fx');
    await userEvent.keyboard('{Escape}');
    expect(input).toHaveValue('');
    expect(address.url.search).toBe('');
    expect(await screen.findByText('Nothing here')).toBeVisible();
  });

  it('shows the answer to the last search, whichever comes first', async () => {
    const waiting: Record<string, (value: unknown) => void> = {};
    answer(
      'GET /media/search',
      ({ params }) => new Promise((resolve) => (waiting[params.q as string] = resolve))
    );
    render(VideosPage);
    await userEvent.type(await box(), 'old{Enter}');
    await userEvent.clear(await box());
    await userEvent.type(await box(), 'new{Enter}');
    await waitFor(() => expect(Object.keys(waiting)).toEqual(['old', 'new']));
    waiting.new(page([hit('New one')]));
    waiting.old(page([hit('Old one')]));
    expect(await screen.findByRole('button', { name: /New one/ })).toBeVisible();
    expect(screen.queryByRole('button', { name: /Old one/ })).toBeNull();
  });

  it('opens a video that is in another folder than the one shown', async () => {
    const infos: unknown[] = [];
    answer('GET /media/info', ({ params }) => {
      infos.push(params);
      return refuse(400, 'not read here');
    });
    searches(() => [hit('Film', { root: 'movies', path: 'Film/film.mkv' })]);
    openAt('/videos?q=film');
    render(VideosPage);
    await userEvent.click(await screen.findByRole('button', { name: /Film/ }));
    await waitFor(() => expect(infos).toEqual([{ root: 'movies', path: 'Film/film.mkv' }]));
  });

  it('says when nothing matches, and while the library is still being read', async () => {
    answer('GET /media/index', () => ({ status: 'running', log: '120 videos' }));
    searches(() => []);
    openAt('/videos?q=zzz');
    render(VideosPage);
    expect(await screen.findByText('Nothing matches')).toBeVisible();
    expect(screen.getByText(/being read, 120 videos so far/)).toBeVisible();
    cleanup();

    answer('GET /media/index', () => ({ status: 'done', log: '4607 videos' }));
    answer('POST /media/index', () => ({ status: 'queued', log: '' }));
    render(VideosPage);
    await userEvent.click(await screen.findByRole('button', { name: 'Look for new videos' }));
    expect(changes.map(([where]) => where)).toEqual(['POST /media/index']);
  });
});

describe('searching rounds and jobs', () => {
  it('finds a round by name and status', async () => {
    const got: unknown[] = [];
    answer('GET /rounds', ({ params }) => {
      got.push([params.q, params.status, params.source_kind]);
      return page(
        params.q ? [readyRound({ name: 'Winter' })] : [readyRound(), readyRound({ id: 'r2' })]
      );
    });
    openAt('/judge');
    render(JudgePage);
    await userEvent.type(await box(), 'winter{Enter}');
    expect(await screen.findByText('Winter')).toBeVisible();
    await userEvent.selectOptions(screen.getByLabelText('Status'), 'ready');
    await waitFor(() => expect(got.at(-1)).toEqual(['winter', 'ready', undefined]));
    expect(address.url.search).toBe('?q=winter&status=ready');
  });

  it('finds a job, and says when there is none', async () => {
    answer('GET /jobs', ({ params }) => page(params.q === 'pilot' ? [job('pilot')] : []));
    openAt('/queue?q=pilot');
    render(QueuePage);
    expect(await screen.findByText('pilot.mkv')).toBeVisible();
    await userEvent.type(await box(), 'x{Enter}');
    expect(await screen.findByText('Nothing matches')).toBeVisible();
    expect(screen.queryByText('pilot.mkv')).toBeNull();
    await userEvent.keyboard('{Escape}');
    expect(await screen.findByText('The queue is empty')).toBeVisible();
  });
});
