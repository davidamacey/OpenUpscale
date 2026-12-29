import { render, screen, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import AppSidebar from '#lib/components/shell/AppSidebar.svelte';
import { lastSection, rememberSection } from '#lib/lastSection.js';
import { systemStore } from '#lib/stores/system.svelte.js';
import { load } from '../routes/+page';
import PhotosPage from '../routes/photos/+page.svelte';
import { openAt } from './navigation.svelte';
import { answer, engine, ENGINES, page, SYSTEM } from './server';

vi.mock('$app/state', () => import('./navigation.svelte'));
vi.mock('$app/navigation', () => import('./navigation.svelte'));

beforeEach(() => openAt('/photos/results/a'));

describe('getting around', () => {
  it('has videos and photos first, and marks where one is', () => {
    render(AppSidebar);
    const links = within(screen.getByRole('navigation', { name: 'Main' })).getAllByRole('link');
    expect(links.map((link) => link.textContent.trim())).toEqual([
      'Videos',
      'Photos',
      'Queue',
      'Judge',
      'Models',
      'Settings',
    ]);
    expect(links.filter((link) => link.ariaCurrent === 'page')).toEqual([links[1]]);
  });

  it('says what the app is when the logo is clicked', async () => {
    systemStore.data = SYSTEM;
    answer('GET /engines', () => ENGINES);
    render(AppSidebar);
    const logo = screen.getByRole('button', { name: 'About OpenUpscale' });
    await userEvent.click(logo);
    const dialog = screen.getByRole('dialog', { name: 'About OpenUpscale' });
    expect(
      within(dialog).getByText(/OpenUpscale 0\.1\.0, licensed under the GNU AGPL/)
    ).toBeVisible();
    expect(within(dialog).getByRole('link', { name: 'source code' })).toHaveAttribute(
      'href',
      'https://github.com/davidamacey/OpenUpscale'
    );
    expect(within(dialog).getByRole('link', { name: 'documentation' })).toHaveAttribute(
      'href',
      'https://davidamacey.github.io/OpenUpscale/'
    );
    await within(dialog).findByText('Engine span');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Close' }));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(logo).toHaveFocus();
  });

  it('credits the authors of the models whose licence asks for it, with links', async () => {
    systemStore.data = SYSTEM;
    const credit = 'Webphoto by its author, CC-BY-4.0';
    answer('GET /engines', () => [engine('span'), engine('webphoto', { credit })]);
    render(AppSidebar);
    await userEvent.click(screen.getByRole('button', { name: 'About OpenUpscale' }));
    const dialog = within(screen.getByRole('dialog', { name: 'About OpenUpscale' }));
    await userEvent.click(dialog.getByText('Licences of the models'));
    expect(await dialog.findByText(credit)).toBeVisible();
    expect(dialog.getByRole('link', { name: 'About this model: Engine webphoto' })).toHaveAttribute(
      'href',
      'https://example.org/webphoto'
    );
    expect(dialog.getByRole('link', { name: 'Licence of Engine webphoto' })).toHaveAttribute(
      'href',
      'https://example.org/webphoto/licence'
    );
    expect(dialog.queryByRole('link', { name: 'Licence of Engine span' })).not.toBeInTheDocument();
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
