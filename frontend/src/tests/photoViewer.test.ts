import { render, screen, waitFor } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import SyncedViewer from '#lib/components/viewer/SyncedViewer.svelte';

const picture = (id: string) => `/api/outputs/${id}/picture`;
const clip = {
  id: 'c1',
  frame_rate: 0,
  original: { status: 'done' as const, video_url: null },
  original_picture_url: '/api/clips/c1/original/picture',
  outputs: ['a', 'b'].map((id) => ({
    id,
    label: id.toUpperCase(),
    video_url: null,
    picture_url: picture(id),
  })),
};
const open = () => render(SyncedViewer, { label: 'Blind viewer', media: 'photo', clip }).container;
const image = (name: string) => screen.getByRole<HTMLImageElement>('img', { name, hidden: true });
const shown = (container: HTMLElement) =>
  [...container.querySelectorAll('figure')]
    .filter((f) => f.getAttribute('aria-hidden') !== 'true')
    .map((f) => f.textContent?.trim());
const arrives = (img: HTMLImageElement, width: number, height: number) => {
  Object.defineProperties(img, {
    naturalWidth: { value: width },
    naturalHeight: { value: height },
  });
  img.dispatchEvent(new Event('load'));
};

afterEach(() => vi.unstubAllGlobals());

describe('the viewer with photos', () => {
  it('shows pictures without anything to play', () => {
    const container = open();
    expect(image('A')).toHaveAttribute('src', picture('a'));
    expect(image('Original')).toHaveAttribute('src', '/api/clips/c1/original/picture');
    expect(container.querySelector('video')).toBeNull();
    expect(screen.queryByRole('button', { name: /Play|Loop|Sound|frame/ })).toBeNull();
    expect(screen.queryByRole('slider', { name: 'Position' })).toBeNull();
  });

  it('switches, wipes and zooms as with videos, and leaves the playing keys to the page', async () => {
    const container = open();
    await userEvent.keyboard('2');
    expect(shown(container)).toEqual(['B']);
    await userEvent.keyboard('w');
    expect(shown(container)).toEqual(['Original', 'B']);
    await userEvent.keyboard('+');
    expect(screen.getByRole('button', { name: '150%' })).toBeVisible();
    const right = new KeyboardEvent('keydown', {
      key: 'ArrowRight',
      cancelable: true,
      bubbles: true,
    });
    document.body.dispatchEvent(right);
    expect(right.defaultPrevented).toBe(false);
  });

  it('goes to one pixel of the result on one of the screen', async () => {
    const container = open();
    vi.spyOn(container.querySelector('figure')!, 'clientWidth', 'get').mockReturnValue(512);
    arrives(image('A'), 2048, 1024);
    await waitFor(() =>
      expect(image('A').closest<HTMLElement>('[style*="aspect"]')!.style.aspectRatio).toBe('2 / 1')
    );
    await userEvent.click(screen.getByRole('button', { name: 'True pixels' }));
    expect(screen.getByRole('button', { name: '400%' })).toBeVisible();
  });

  it('waits for a busy server, and offers to load a picture again that is gone', async () => {
    let status = 503;
    vi.stubGlobal('fetch', async () => new Response(null, { status }));
    open();
    image('A').dispatchEvent(new Event('error'));
    expect(await screen.findByText('The picture is being made')).toBeInTheDocument();
    status = 404;
    image('B').dispatchEvent(new Event('error'));
    await userEvent.click(await screen.findByText('Load B again'));
    expect(image('B')).toHaveAttribute('src', picture('b'));
  });
});
