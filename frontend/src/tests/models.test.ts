import { render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { systemStore } from '#lib/stores/system.svelte.js';
import type { Engine } from '#lib/api/types.js';
import ModelsPage from '../routes/models/+page.svelte';
import { openAt } from './navigation.svelte';
import {
  answer,
  changes,
  engine,
  PHOTO_ENGINES,
  PHOTO_OPTIONS,
  PRESETS,
  refuse,
  SYSTEM,
} from './server';

vi.mock('$app/state', () => import('./navigation.svelte'));
vi.mock('$app/navigation', () => import('./navigation.svelte'));

let models: Engine[];
const change = (id: string, changed: Partial<Engine>): Engine => {
  models = models.map((model) => (model.id === id ? { ...model, ...changed } : model));
  return models.find((model) => model.id === id)!;
};
const card = (name: string) => within(screen.getByRole('article', { name }));
const open = async () => {
  render(ModelsPage);
  await screen.findByRole('article', { name: 'Engine span' });
};

beforeEach(() => {
  openAt('/models');
  systemStore.data = SYSTEM;
  models = [
    engine('lanczos', { state: 'built-in', kinds: ['film', 'animation'] }),
    engine('span', { state: 'ready', kinds: ['live-action', 'film'], removable: true }),
    engine('anime', { state: 'missing', installed: false, kinds: ['animation'] }),
  ];
  answer('GET /engines', () => models);
});

describe('the Models page', () => {
  it('says of each model what it is for, its terms and where it is suggested', async () => {
    await open();
    const ready = within(screen.getByRole('region', { name: 'Ready' }));
    expect(ready.getAllByRole('article')).toHaveLength(2);
    const span = card('Engine span');
    expect(span.getByText('Good for span')).toBeVisible();
    expect(span.getByText('Weak at span')).toBeVisible();
    expect(span.getByText('Suggested for Live action, Film')).toBeVisible();
    expect(span.getByRole('link', { name: 'Licence' })).toHaveAttribute(
      'href',
      'https://example.org/span/licence'
    );
    expect(card('Engine lanczos').queryByRole('button')).toBeNull();
  });

  it('warns of a model that is very slow and needs a large card', async () => {
    models = [...models, engine('big-model', { cost: 'extreme', needs_gb: 22 })];
    await open();
    const slow = card('Engine big-model');
    expect(slow.getByText('Very slow')).toBeVisible();
    expect(slow.getByText('Needs 22 GB of graphics memory')).toBeVisible();
    expect(card('Engine span').queryByText(/graphics memory/)).toBeNull();
  });

  it('says where a model was judged best', async () => {
    answer('GET /presets', () =>
      PRESETS.map((p) => (p.id === 'film' ? { ...p, basis: 'judged' as const } : p))
    );
    await open();
    expect(card('Engine span').getByText('Judged best by you for Film')).toBeVisible();
    expect(card('Engine span').getByText('Suggested for Live action')).toBeVisible();
  });

  it('downloads one model and follows it until it is ready', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    try {
      answer('POST /engines/anime/download', () => change('anime', { state: 'waiting' }));
      await open();
      await user.click(card('Engine anime').getByRole('button', { name: 'Download 5.0 MB' }));
      expect(changes).toEqual([['POST /engines/anime/download', undefined]]);
      expect(card('Engine anime').getByText('Waiting')).toBeVisible();
      change('anime', { state: 'downloading', bytes_done: 2_000_000 });
      await vi.advanceTimersByTimeAsync(2100);
      expect(card('Engine anime').getByText('Downloading, 40%')).toBeVisible();
      expect(card('Engine anime').getByRole('progressbar')).toHaveValue(2_000_000);
      change('anime', { state: 'ready', installed: true });
      await vi.advanceTimersByTimeAsync(2100);
      expect(card('Engine anime').getByText('Ready')).toBeVisible();
    } finally {
      vi.useRealTimers();
    }
  });

  it('shows a damaged file and why a download failed', async () => {
    change('span', { state: 'damaged', installed: false });
    change('anime', { state: 'failed', note: 'checksum does not match' });
    await open();
    expect(card('Engine span').getByText('Damaged')).toBeVisible();
    expect(card('Engine span').getByRole('button', { name: /^Download/ })).toBeEnabled();
    expect(card('Engine anime').getByText('checksum does not match')).toBeVisible();
  });

  it('removes a model only after a confirmation that says what it frees', async () => {
    answer('DELETE /engines/span/weights', () => refuse(409, 'a video in the queue needs it'));
    await open();
    await userEvent.click(card('Engine span').getByRole('button', { name: 'Remove' }));
    expect(changes).toEqual([]);
    const dialog = within(screen.getByRole('dialog'));
    expect(dialog.getByText(/5\.0 MB/)).toBeVisible();
    await userEvent.click(dialog.getByRole('button', { name: 'Remove' }));
    expect(changes).toEqual([['DELETE /engines/span/weights', undefined]]);
    expect(card('Engine span').getByText('Ready')).toBeVisible();
  });

  it('shows only the models for photos, with what they are for and whom to credit', async () => {
    answer('GET /photos/options', () => PHOTO_OPTIONS);
    const credit = 'Webphoto by its author, CC-BY-4.0';
    models = [...models, ...PHOTO_ENGINES.map((one) => ({ ...one, credit }))];
    await open();
    await userEvent.selectOptions(screen.getByLabelText('Videos or photos'), 'Photos');
    await waitFor(() => expect(screen.queryByRole('article', { name: 'Engine span' })).toBeNull());
    expect(screen.queryByLabelText('Kind of source')).toBeNull();
    const web = card('Engine webphoto');
    expect(web.getByText(credit)).toBeVisible();
    expect(web.getByText(/^Suggested for Photo/)).toBeVisible();
    expect(card('Engine dejpg').getByText('Cleans first')).toBeVisible();
    expect(web.queryByText('Cleans first')).toBeNull();
  });

  it('shows only the models for one kind of source', async () => {
    await open();
    await userEvent.selectOptions(screen.getByLabelText('Kind of source'), 'Animation');
    await waitFor(() => expect(screen.queryByRole('article', { name: 'Engine span' })).toBeNull());
    expect(screen.getAllByRole('article')).toHaveLength(2);
  });
});
