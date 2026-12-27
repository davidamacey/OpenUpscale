import { render, screen, waitFor } from '@testing-library/svelte';
import { describe, expect, it, vi } from 'vitest';
import JudgePage from '../routes/judge/+page.svelte';
import { answer, page, readyRound } from './server';

const rows = () =>
  screen.getAllByRole('link').filter((a) => a.getAttribute('href')?.includes('/judge/'));

describe('the list of rounds', () => {
  it('survives a double click on Load more', async () => {
    const all = Array.from({ length: 30 }, (_, i) =>
      readyRound({ id: `r${i}`, name: `Round ${i}` })
    );
    let asked = 0;
    answer('GET /rounds', ({ params }) => {
      if (params.cursor) asked += 1;
      return params.cursor ? page(all.slice(25)) : page(all.slice(0, 25), 'r24');
    });
    render(JudgePage);
    const button = await screen.findByRole('button', { name: 'Load more' });
    button.click();
    button.click();
    await waitFor(() => expect(rows()).toHaveLength(30));
    expect(asked).toBe(1);
  });

  it('follows a round until it is ready, then stops asking', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      let asked = 0;
      let status: 'rendering' | 'ready' = 'rendering';
      answer('GET /rounds', () => {
        asked += 1;
        return page([readyRound({ status })]);
      });
      render(JudgePage);
      expect(await screen.findByText('Rendering', { selector: '.chip' })).toBeVisible();
      status = 'ready';
      await vi.advanceTimersByTimeAsync(6000);
      expect(screen.getByText('Ready', { selector: '.chip' })).toBeVisible();
      const before = asked;
      await vi.advanceTimersByTimeAsync(20_000);
      expect(asked).toBe(before);
    } finally {
      vi.useRealTimers();
    }
  });

  it('gives a long name a line of its own on a phone', async () => {
    answer('GET /rounds', () => page([readyRound()]));
    render(JudgePage);
    expect(await screen.findByText('Sample Programme')).toHaveClass('basis-full', 'sm:basis-0');
  });
});
