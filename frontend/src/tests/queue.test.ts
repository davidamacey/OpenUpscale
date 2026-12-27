import { render, screen } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import QueueForm from '#lib/components/media/QueueForm.svelte';
import QueuePage from '../routes/queue/+page.svelte';
import { answer, changes, ENGINES, job, page, WRITTEN } from './server';

const form = (folder: boolean) =>
  render(QueueForm, {
    root: 'tv',
    path: 'Show',
    folder,
    engines: ENGINES,
    profiles: [
      { source_kind: 'film', engine: 'span', round_id: null },
      { source_kind: 'animation', engine: 'vsr', round_id: null },
    ],
  });
const model = () => screen.getByLabelText('Model');
const kind = () => screen.getByLabelText('Kind of source');

describe('queueing', () => {
  it('queues a whole folder only after a confirmation', async () => {
    answer('POST /jobs', () => ({ jobs: [job('a'), job('b')], finished: 0, skipped: 0 }));
    form(true);
    await userEvent.selectOptions(model(), 'span');
    await userEvent.click(screen.getByRole('button', { name: 'Queue' }));
    expect(changes).toEqual([]);
    await userEvent.click(screen.getByRole('button', { name: 'Queue them' }));
    const body = {
      root: 'tv',
      path: 'Show',
      engine: 'span',
      height: 1080,
      motion: 'auto',
      output_settings: WRITTEN,
      on_existing: 'skip',
    };
    expect(changes).toEqual([['POST /jobs', body]]);
  });

  it('starts from the model saved on Judge for the kind of source', async () => {
    form(false);
    await userEvent.selectOptions(kind(), 'Film');
    expect(model()).toHaveValue('span');
    // Another choice still goes.
    await userEvent.selectOptions(model(), 'lanczos');
    expect(model()).toHaveValue('lanczos');
  });

  it('sends how the file is written, and drops a depth the codec lacks', async () => {
    answer('POST /jobs', () => ({ jobs: [job('a')], finished: 0, skipped: 0 }));
    form(false);
    await userEvent.selectOptions(model(), 'span');
    await userEvent.selectOptions(screen.getByLabelText('Quality'), 'best');
    await userEvent.click(screen.getByText('More file options'));
    await userEvent.selectOptions(screen.getByLabelText('Bit depth'), '10');
    await userEvent.selectOptions(screen.getByLabelText('Codec'), 'h264');
    expect(screen.getByLabelText('Bit depth')).toHaveValue('8');
    expect(screen.getByRole('option', { name: '10 (not with H264)' })).toBeDisabled();
    expect(screen.getByRole('option', { name: 'Av1 (no encoder)' })).toBeDisabled();
    await userEvent.click(screen.getByRole('button', { name: 'Queue' }));
    const [[, sent]] = changes as [string, { output_settings: unknown }][];
    expect(sent.output_settings).toEqual({ ...WRITTEN, quality: 'best', codec: 'h264' });
  });

  it('says why no model is filled in', async () => {
    form(false);
    await userEvent.selectOptions(kind(), 'Animation');
    expect(model()).toHaveValue('');
    expect(screen.getByText('Engine vsr is saved for animation but not installed.')).toBeVisible();
    await userEvent.selectOptions(kind(), 'Interlaced');
    expect(screen.getByText('No model is saved for interlaced yet.')).toBeVisible();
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
      render(QueuePage);
      expect(await screen.findAllByRole('article')).toHaveLength(5);
      all.unshift(...Array.from({ length: 40 }, (_, i) => job(`new-${i}`)));
      await vi.advanceTimersByTimeAsync(3500);
      expect(screen.getAllByRole('article')).toHaveLength(25);
      const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
      await user.click(screen.getByRole('button', { name: 'Load more' }));
      expect(await screen.findByText('old-4.mkv')).toBeVisible();
      expect(screen.getAllByRole('heading', { level: 2 }).map((h) => h.textContent)).toEqual(
        all.map((j) => j.source)
      );
    } finally {
      vi.useRealTimers();
    }
  });
});
