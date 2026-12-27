import { cleanup, render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import RoundView from '#lib/components/judge/RoundView.svelte';
import type { Round } from '#lib/api/types.js';
import { answer, changes, readyRound, refuse, scoredRound } from './server';

const open = async (round = readyRound()) => {
  answer('GET /rounds/r1', () => round);
  const { container } = render(RoundView, { id: 'r1' });
  await screen.findByRole('heading', { name: round.name });
  return container;
};
const rank = (label: string, value: number) =>
  within(screen.getByRole('group', { name: `Rank of ${label}, 1 is best` })).getByRole('radio', {
    name: String(value),
  });
const saveButton = () => screen.getByRole('button', { name: 'Save scores and reveal' });
const videos = (container: HTMLElement) => [...container.querySelectorAll('video')];

describe('judging a round', () => {
  it('names nothing and shows no result before the scores are saved', async () => {
    await open();
    expect(screen.getAllByRole('radio')).toHaveLength(4);
    expect(screen.queryByText(/revealed|Engine|^Rank \d/)).toBeNull();
  });

  it('shows the output whose button is pressed', async () => {
    const container = await open();
    const shown = () =>
      [...container.querySelectorAll('figure')]
        .filter((f) => f.getAttribute('aria-hidden') !== 'true')
        .map((f) => [f.textContent?.trim(), f.querySelector('video')?.getAttribute('src')]);
    expect(shown()).toEqual([['A', '/api/outputs/out-a/video']]);
    await userEvent.click(screen.getByRole('button', { name: '2 B' }));
    expect(shown()).toEqual([['B', '/api/outputs/out-b/video']]);
    await userEvent.click(screen.getByRole('button', { name: '1 A' }));
    expect(shown()).toEqual([['A', '/api/outputs/out-a/video']]);
  });

  it('saves every score once, after a confirmation, and then shows the names', async () => {
    answer('PUT /rounds/r1/scores', scoredRound);
    await open();
    expect(saveButton()).toBeDisabled();
    await userEvent.click(rank('A', 2));
    await userEvent.click(rank('B', 1));
    await userEvent.type(screen.getByLabelText('Note on B'), 'crisp');
    await userEvent.click(saveButton());
    expect(changes).toEqual([]);

    await userEvent.click(screen.getByRole('button', { name: 'Save and reveal' }));
    expect(await screen.findByText('Rank 2')).toBeVisible();
    expect(screen.getAllByText('Engine lanczos')[0]).toBeVisible();
    expect(changes).toEqual([
      [
        'PUT /rounds/r1/scores',
        {
          scores: [
            { output_id: 'out-a', rank: 2, severe: false, note: '' },
            { output_id: 'out-b', rank: 1, severe: false, note: 'crisp' },
          ],
        },
      ],
    ]);
  });

  it('keeps unsaved scores over a reload', async () => {
    await open();
    await userEvent.click(rank('A', 2));
    await userEvent.type(screen.getByLabelText('Note on A'), 'soft');
    cleanup();
    await open();
    expect(rank('A', 2)).toBeChecked();
    expect(screen.getByLabelText('Note on A')).toHaveValue('soft');
    expect(rank('B', 1)).not.toBeChecked();
  });

  it('waits for the render and opens the viewer by itself', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      let round: Round = readyRound({ status: 'rendering' });
      answer('GET /rounds/r1', () => round);
      render(RoundView, { id: 'r1' });
      expect(await screen.findByText(/^Rendering/)).toBeVisible();
      expect(screen.queryByRole('button', { name: 'Play' })).toBeNull();
      round = readyRound();
      await vi.advanceTimersByTimeAsync(7000);
      expect(screen.getByRole('button', { name: 'Play' })).toBeVisible();
    } finally {
      vi.useRealTimers();
    }
  });

  it('shows the names when the round was scored in another tab', async () => {
    await open();
    await userEvent.click(rank('A', 1));
    await userEvent.click(rank('B', 2));
    answer('PUT /rounds/r1/scores', () => refuse(409, 'the round is scored already'));
    answer('GET /rounds/r1', scoredRound);
    await userEvent.click(saveButton());
    await userEvent.click(screen.getByRole('button', { name: 'Save and reveal' }));
    expect(await screen.findByText('Rank 2')).toBeVisible();
    expect(screen.queryByRole('button', { name: 'Save scores and reveal' })).toBeNull();
  });
});

describe('the blind viewer', () => {
  const frames = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12];
  it.each([24000 / 1001, 60000 / 1001])('steps through every frame at %f fps', async (rate) => {
    const round = readyRound();
    round.clips[0].frame_rate = rate;
    const container = await open(round);
    const next = screen.getByRole('button', { name: 'Forward one frame' });
    for (const frame of frames) {
      await userEvent.click(next);
      expect(Math.floor(videos(container)[1].currentTime * rate)).toBe(frame);
    }
  });

  it('asks for a video that failed again, and saves nothing until it plays', async () => {
    const container = await open();
    await userEvent.click(rank('A', 1));
    await userEvent.click(rank('B', 2));
    expect(saveButton()).toBeEnabled();
    videos(container)[1].dispatchEvent(new Event('error'));
    await waitFor(() => expect(videos(container)).toHaveLength(1));
    expect(saveButton()).toBeDisabled();
    expect(screen.getByText('Not playable, load again before you save: clip 1, B')).toBeVisible();

    await userEvent.click(screen.getByRole('button', { name: '2 B' }));
    await userEvent.click(screen.getByRole('button', { name: 'Load B again' }));
    expect(videos(container)).toHaveLength(2);
    expect(saveButton()).toBeEnabled();
  });

  it('puts a video that is loaded again at the time of the others', async () => {
    const container = await open();
    await userEvent.click(screen.getByRole('button', { name: 'Forward one frame' }));
    videos(container)[1].dispatchEvent(new Event('error'));
    await userEvent.click(await screen.findByText('Load B again'));
    const [a, b] = videos(container);
    expect(b.currentTime).toBe(0);
    b.dispatchEvent(new Event('loadedmetadata'));
    expect(b.currentTime).toBe(a.currentTime);
    expect(a.currentTime).toBeGreaterThan(0);
  });

  const wheel = (target: Element, ctrlKey: boolean) => {
    const event = new WheelEvent('wheel', {
      deltaY: -200,
      ctrlKey,
      cancelable: true,
      bubbles: true,
    });
    target.dispatchEvent(event);
    return event.defaultPrevented;
  };

  it('leaves the wheel to the page, and zooms with Ctrl', async () => {
    const container = await open();
    const pane = videos(container)[0].parentElement!;
    pane.getBoundingClientRect = () => new DOMRect(0, 0, 400, 300);
    expect(wheel(pane, false)).toBe(false);
    expect(screen.getByRole('button', { name: '100%' })).toBeVisible();
    expect(pane).not.toHaveClass('touch-none');

    expect(wheel(pane, true)).toBe(true);
    expect(await screen.findByRole('button', { name: '165%' })).toBeVisible();
    expect(pane).toHaveClass('touch-none');
  });

  it('plays with Space after an output was picked with the mouse', async () => {
    const container = await open();
    await userEvent.click(screen.getByRole('button', { name: '2 B' }));
    await userEvent.keyboard(' ');
    expect(videos(container).map((v) => v.paused)).toEqual([false, false]);
  });
});
