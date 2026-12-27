import { expect, it } from 'vitest';
import { PRESETS } from '../tests/server';
import { followers, rememberPreset, startPreset } from './lastPreset';

it('starts with the preset of the folder, then with the one used there last', () => {
  const kept = new Map<string, string>();
  const storage = {
    getItem: (key: string) => kept.get(key) ?? null,
    setItem: (key: string, value: string) => void kept.set(key, value),
  };
  expect(startPreset(PRESETS, 'home', storage)?.id).toBe('home-video');
  expect(startPreset(PRESETS, 'elsewhere', storage)?.id).toBe(PRESETS[0].id);
  expect(startPreset(PRESETS, 'home', storage, 'plain-resize')?.id).toBe('plain-resize');
  expect(startPreset(PRESETS, 'home', storage, 'gone')?.id).toBe('home-video');
  rememberPreset(storage, 'home', 'film');
  expect(startPreset(PRESETS, 'home', storage, 'plain-resize')?.id).toBe('film');
  expect(startPreset(PRESETS, 'tv', storage)?.id).toBe('live-action');
  // One that was deleted since.
  rememberPreset(storage, 'home', 'gone');
  expect(startPreset(PRESETS, 'home', storage)?.id).toBe('home-video');
});

it('names the presets that a judged model changes', () => {
  const own = { ...PRESETS[1], id: 'x', name: 'Mine' };
  const fixed = { ...own, name: 'Fixed', engine: 'span' };
  expect(followers([...PRESETS, own, fixed], 'film')).toBe('Film, Mine');
});
