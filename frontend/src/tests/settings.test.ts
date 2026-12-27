import { render, screen, waitFor } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it } from 'vitest';
import { systemStore } from '#lib/stores/system.svelte.js';
import SettingsPage from '../routes/settings/+page.svelte';
import { answer, changes, SYSTEM } from './server';

beforeEach(() => {
  systemStore.data = SYSTEM;
  answer('GET /system/smoke', () => ({ status: 'idle', log: '' }));
});

describe('the Settings page', () => {
  it('saves the preferences, with card memory in GB', async () => {
    answer('PUT /preferences', ({ body }) => body);
    render(SettingsPage);
    const space = await screen.findByLabelText(/Space to keep free/);
    await userEvent.clear(space);
    await userEvent.type(space, '50');
    const memory = screen.getByLabelText(/Card memory/);
    await userEvent.clear(memory);
    await userEvent.type(memory, '4');
    await userEvent.selectOptions(screen.getByLabelText(/Preset to start with/), 'Film');
    await userEvent.click(screen.getByRole('button', { name: 'Save' }));
    const sent = { default_preset: 'film', min_free_disk_gb: 50, min_free_gpu_mb: 4096 };
    expect(changes).toEqual([['PUT /preferences', sent]]);
  });

  it('names the version, and copies a report without folders', async () => {
    const user = userEvent.setup();
    render(SettingsPage);
    expect(screen.getByText(/OpenUpscale 0.1.0/)).toBeVisible();
    const copy = screen.getByRole('button', { name: 'Copy a report for help' });
    await waitFor(() => expect(copy).toBeEnabled());
    await user.click(copy);
    await waitFor(async () =>
      expect(await navigator.clipboard.readText()).toContain('Models ready: lanczos, span')
    );
    expect(await navigator.clipboard.readText()).not.toContain('/media');
  });
});
