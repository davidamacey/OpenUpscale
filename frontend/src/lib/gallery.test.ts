import { render } from 'svelte/server';
import { describe, expect, it } from 'vitest';
import MediaCard from './components/media/MediaCard.svelte';
import ViewSwitch from './components/media/ViewSwitch.svelte';
import { loadView, saveView } from './gallery';
import type { MediaEntry } from './api/types';

function memory(): Pick<Storage, 'getItem' | 'setItem'> {
  const kept = new Map<string, string>();
  return {
    getItem: (key) => kept.get(key) ?? null,
    setItem: (key, value) => void kept.set(key, value),
  };
}

const episode: MediaEntry = {
  name: 's07e03.mkv',
  path: 'Show/s07e03.mkv',
  is_dir: false,
  size_bytes: 2_000_000,
  thumb_url: '/api/media/thumb?root=tv',
  title: 'Pilot',
  subtitle: 'S7 E3',
  summary: null,
  poster: false,
};

const card = (entry: MediaEntry, selected = false) =>
  render(MediaCard, { props: { entry, selected, onpick: () => {} } }).body;

describe('view choice', () => {
  it('is the grid until the list is chosen, and is remembered', () => {
    const storage = memory();
    expect(loadView(storage)).toBe('grid');
    saveView(storage, 'list');
    expect(loadView(storage)).toBe('list');
  });

  it('survives a blocked storage', () => {
    const blocked = () => {
      throw new Error('blocked');
    };
    expect(loadView({ getItem: blocked })).toBe('grid');
    expect(() => saveView({ setItem: blocked }, 'list')).not.toThrow();
  });

  it('presses the current button of the switch', () => {
    const { body } = render(ViewSwitch, { props: { view: 'list', onchange: () => {} } });
    expect(body).toMatch(/aria-label="List view"[^>]*aria-pressed="true"/);
    expect(body).toMatch(/aria-label="Grid view"[^>]*aria-pressed="false"/);
  });
});

describe('media card', () => {
  it('shows the picture, lazy, with the title and one line', () => {
    const body = card(episode, true);
    expect(body).toContain('loading="lazy"');
    expect(body).toContain('aspect-video');
    expect(body).toContain('Pilot');
    expect(body).toContain('S7 E3');
    expect(body).toContain('aria-current="true"');
  });

  it('falls back to the file name, its size and the icon', () => {
    const body = card({ ...episode, title: null, subtitle: null, thumb_url: null });
    expect(body).toContain('s07e03.mkv');
    expect(body).toMatch(/2(\.0)? MB/);
    expect(body).not.toContain('<img');
    expect(body).not.toContain('aria-current');
  });

  it('is upright for a poster', () => {
    expect(card({ ...episode, is_dir: true, poster: true })).toContain('aspect-2/3');
  });
});
