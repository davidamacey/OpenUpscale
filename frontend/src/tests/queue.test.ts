import { render, screen } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import QueueForm from '#lib/components/media/QueueForm.svelte';
import QueuePage from '../routes/queue/+page.svelte';
import { answer, changes, ENGINES, job, page, PRESETS, WRITTEN } from './server';

const form = (folder: boolean, presets = PRESETS, root = 'tv') =>
  render(QueueForm, { root, path: 'Show', folder, lines: 288, engines: ENGINES, presets });
const preset = () => screen.getByLabelText('What is it?');
const queue = () => userEvent.click(screen.getByRole('button', { name: 'Queue' }));
const asked = { root: 'tv', path: 'Show', overrides: {}, on_existing: 'skip' };

describe('queueing', () => {
  it('queues a whole folder only after a confirmation', async () => {
    answer('POST /jobs', () => ({ jobs: [job('a'), job('b')], finished: 0, skipped: 0 }));
    form(true);
    await queue();
    expect(changes).toEqual([]);
    await userEvent.click(screen.getByRole('button', { name: 'Queue them' }));
    expect(changes).toEqual([['POST /jobs', { ...asked, preset_id: 'live-action' }]]);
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
    answer('POST /jobs', () => ({ jobs: [job('a')], finished: 0, skipped: 0 }));
    form(false);
    await userEvent.click(screen.getByText('Change settings'));
    await userEvent.selectOptions(screen.getByLabelText('Quality'), 'best');
    await userEvent.click(screen.getByText('More file options'));
    await userEvent.selectOptions(screen.getByLabelText('Bit depth'), '10');
    await userEvent.selectOptions(screen.getByLabelText('Codec'), 'h264');
    expect(screen.getByLabelText('Bit depth')).toHaveValue('8');
    expect(screen.getByRole('option', { name: '10 (not with H264)' })).toBeDisabled();
    expect(screen.getByRole('option', { name: 'Av1 (no encoder)' })).toBeDisabled();
    expect(screen.getByText(/with your changes/)).toBeVisible();
    await queue();
    const output_settings = { ...WRITTEN, quality: 'best', codec: 'h264' };
    expect(changes).toEqual([
      ['POST /jobs', { ...asked, preset_id: 'live-action', overrides: { output_settings } }],
    ]);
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
