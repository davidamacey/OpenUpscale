import { render, screen, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import RoundView from '#lib/components/judge/RoundView.svelte';
import { basket, photoBasket } from '#lib/stores/basket.svelte.js';
import JudgePage from '../routes/judge/+page.svelte';
import { openAt, visits } from './navigation.svelte';
import {
  answer,
  changes,
  ENGINES,
  page,
  PHOTO_ENGINES,
  readyPhotoRound,
  readyRound,
  refuse,
} from './server';

vi.mock('$app/state', () => import('./navigation.svelte'));
vi.mock('$app/navigation', () => import('./navigation.svelte'));

const press = (name: string | RegExp) => userEvent.click(screen.getByRole('button', { name }));

beforeEach(() => {
  basket.clear();
  photoBasket.clear();
  openAt('/judge');
  answer('GET /engines', () => [...ENGINES, ...PHOTO_ENGINES]);
});

describe('making a round of photos', () => {
  const area = { x: 100, y: 200, w: 1024, h: 1024 };

  it('asks for the areas that were picked, with models for photos only', async () => {
    photoBasket.add({ root: 'pictures', path: 'a.jpg', area });
    answer('POST /photos/rounds', () => readyPhotoRound());
    render(JudgePage);
    expect(await screen.findByText('pictures/a.jpg')).toBeVisible();
    // Only photos were picked, so it is about photos already.
    expect(screen.getByRole('radio', { name: 'Photos' })).toBeChecked();
    const models = within(screen.getByRole('group', { name: /^Models to compare/ }));
    expect(models.getAllByRole('checkbox').map((box) => box.getAttribute('value'))).toEqual([
      'webphoto',
      'lines',
    ]);
    expect(screen.getByRole('checkbox', { name: /^Held-out parts/ })).toBeVisible();
    await userEvent.type(screen.getByLabelText('Name'), 'Birds');
    await userEvent.selectOptions(
      within(screen.getByRole('form', { name: 'New blind round' })).getByLabelText(
        'Kind of source'
      ),
      'Drawing'
    );
    for (const box of models.getAllByRole('checkbox')) await userEvent.click(box);
    await press('Create round');
    const body = {
      name: 'Birds',
      source_kind: 'drawing',
      held_out: false,
      scale: 2,
      clips: [{ root: 'pictures', path: 'a.jpg', area }],
      engines: ['webphoto', 'lines'],
    };
    expect(changes).toEqual([['POST /photos/rounds', body]]);
    expect(visits.map(([to]) => to)).toEqual(['/judge/r1']);
    expect(photoBasket.clips).toEqual([]);
  });

  it('takes the middle of each area when the picture grows more', async () => {
    photoBasket.add({ root: 'pictures', path: 'a.jpg', area });
    answer('POST /photos/rounds', () => readyPhotoRound());
    render(JudgePage);
    await screen.findByText('pictures/a.jpg');
    await userEvent.type(screen.getByLabelText('Name'), 'Birds');
    await userEvent.selectOptions(screen.getByLabelText('Size'), '4');
    expect(screen.getByText(/the middle 512 x 512 pixels/)).toBeVisible();
    for (const name of ['Engine webphoto', 'Engine lines'])
      await userEvent.click(screen.getByRole('checkbox', { name }));
    await press('Create round');
    const [[, sent]] = changes as [string, { clips: unknown }][];
    expect(sent.clips).toEqual([
      { root: 'pictures', path: 'a.jpg', area: { x: 356, y: 456, w: 512, h: 512 } },
    ]);
  });
});

describe('the list of rounds', () => {
  it('shows those of one medium, and names the kinds of both', async () => {
    let asked: unknown;
    answer('GET /rounds', ({ params }) => {
      asked = params.media;
      return page([readyRound(), readyPhotoRound({ id: 'r2', name: 'Birds' })]);
    });
    render(JudgePage);
    expect(await screen.findByText('Birds')).toBeVisible();
    expect(screen.getByText('Drawing', { selector: '.chip' })).toBeVisible();
    await userEvent.selectOptions(screen.getByLabelText('Videos or photos'), 'photo');
    await vi.waitFor(() => expect(asked).toBe('photo'));
  });

  it('works while the api knows nothing of photos', async () => {
    answer('GET /photos/options', () => refuse(503, 'not yet'));
    answer('GET /rounds', () => page([readyRound()]));
    render(JudgePage);
    expect(await screen.findByText('Sample Programme')).toBeVisible();
  });

  it('keeps the results of videos and photos apart', async () => {
    const result = {
      clips: 8,
      wins: 6,
      held_out_clips: 8,
      held_out_wins: 6,
      severe: 0,
      passes: true,
      graded_clips: 0,
      median_grade: null,
      flagged_clips: 0,
    };
    answer('GET /results', () => [
      { ...result, source_kind: 'film', engine: 'span' },
      { ...result, source_kind: 'drawing', engine: 'lines' },
    ]);
    render(JudgePage);
    const table = async (name: string) => within(await screen.findByRole('table', { name }));
    const photos = await table('Results for photos');
    expect(photos.getByText('Engine lines')).toBeVisible();
    expect(photos.queryByText('Engine span')).toBeNull();
    expect(photos.queryByText(/AI/)).toBeNull();
    expect(photos.getByRole('columnheader', { name: 'Parts won' })).toBeVisible();
    expect((await table('Results for videos')).getByText('Engine span')).toBeVisible();
  });
});

describe('judging photos', () => {
  const open = async () => {
    answer('GET /rounds/r1', () => readyPhotoRound());
    render(RoundView, { id: 'r1' });
    await screen.findByRole('heading', { name: 'Sample Programme' });
  };

  it('says what is shown, and saves only when it is known to be the same picture', async () => {
    answer('PUT /rounds/r1/scores', () => readyPhotoRound({ status: 'scored' }));
    await open();
    expect(await screen.findByText('Drawing, 2x')).toBeVisible();
    expect(screen.getByText('pictures/a.jpg, 1024 x 768 pixels at 100, 50')).toBeVisible();
    expect(document.querySelector('video')).toBeNull();
    const group = (name: string) => within(screen.getByRole('group', { name }));
    for (const [label, rank] of [
      ['A', '2'],
      ['B', '1'],
    ])
      await userEvent.click(
        group(`Rank of ${label}, 1 is best`).getByRole('radio', { name: rank })
      );
    const save = screen.getByRole('button', { name: 'Save scores and reveal' });
    expect(save).toBeDisabled();
    const same = 'Is it still the same picture?';
    await userEvent.click(group(`${same} (A)`).getByRole('radio', { name: 'No' }));
    await userEvent.click(group(`${same} (B)`).getByRole('radio', { name: 'Yes' }));
    await userEvent.click(save);
    await press('Save and reveal');
    const mark = { severe: false, note: '' };
    expect(changes).toEqual([
      [
        'PUT /rounds/r1/scores',
        {
          scores: [
            { ...mark, output_id: 'out-a', rank: 2, same_picture: false },
            { ...mark, output_id: 'out-b', rank: 1, same_picture: true },
          ],
        },
      ],
    ]);
  });

  it('calls each part a part, not a clip', async () => {
    const round = readyPhotoRound({ held_out: true });
    round.clips.push({ ...round.clips[0], id: 'c2' });
    answer('GET /rounds/r1', () => round);
    render(RoundView, { id: 'r1' });
    const parts = within(await screen.findByRole('group', { name: 'Part' }));
    expect(
      parts.getAllByRole('button').map((b) => b.textContent?.replace(/\s+/g, ' ').trim())
    ).toEqual(['Part 1', 'Part 2']);
    expect(screen.getByText(/held-out parts/)).toBeVisible();
    expect(screen.queryByText(/clip/i)).toBeNull();
  });

  it('makes the best model the one for that kind of photo', async () => {
    const scored = readyPhotoRound({ status: 'scored' });
    scored.clips[0].outputs.forEach((o, i) =>
      Object.assign(o, { engine: ['webphoto', 'lines'][i], rank: i + 1, same_picture: i === 0 })
    );
    answer('GET /rounds/r1', () => scored);
    answer('PUT /profiles/drawing', () => ({}));
    render(RoundView, { id: 'r1' });
    expect(await screen.findByText('Another picture')).toBeVisible();
    await userEvent.selectOptions(
      await screen.findByLabelText('Model to use for drawing'),
      'webphoto'
    );
    await press('Use it');
    expect(changes).toEqual([['PUT /profiles/drawing', { engine: 'webphoto', round_id: 'r1' }]]);
  });
});
