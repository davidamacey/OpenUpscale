import { render, screen, within } from '@testing-library/svelte';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import AppSidebar from '#lib/components/shell/AppSidebar.svelte';
import { lastSection, rememberSection } from '#lib/lastSection.js';
import { load } from '../routes/+page';
import PhotosPage from '../routes/photos/+page.svelte';
import { openAt } from './navigation.svelte';
import { answer, page } from './server';

vi.mock('$app/state', () => import('./navigation.svelte'));
vi.mock('$app/navigation', () => import('./navigation.svelte'));

beforeEach(() => openAt('/photos/results/a'));

describe('getting around', () => {
  it('has videos and photos first, and marks where one is', () => {
    render(AppSidebar);
    const links = within(screen.getByRole('navigation', { name: 'Main' })).getAllByRole('link');
    expect(links.map((link) => link.textContent.trim())).toEqual([
      'OpenUpscale',
      'Videos',
      'Photos',
      'Queue',
      'Judge',
      'Models',
      'Settings',
    ]);
    expect(links[0]).toHaveAttribute('href', '/');
    expect(links.filter((link) => link.ariaCurrent === 'page')).toEqual([links[2]]);
  });

  it('opens videos first, and then what was used last', async () => {
    expect(load).toThrow(expect.objectContaining({ location: '/videos' }));
    answer('GET /media/roots', () => ['pictures']);
    answer('GET /photos/browse', () => ({ ...page([]), others: 0 }));
    openAt('/photos');
    render(PhotosPage);
    await screen.findByText('No photos here');
    expect(load).toThrow(expect.objectContaining({ location: '/photos' }));
  });

  it('opens videos when the browser keeps nothing, or something else', () => {
    const blocked = () => {
      throw new Error('blocked');
    };
    expect(lastSection({ getItem: blocked })).toBe('/videos');
    expect(lastSection({ getItem: () => 'https://example.org' })).toBe('/videos');
    expect(() => rememberSection({ setItem: blocked }, '/photos')).not.toThrow();
  });
});
