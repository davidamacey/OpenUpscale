import { render, screen, waitFor } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it } from 'vitest';
import { systemStore } from '#lib/stores/system.svelte.js';
import SettingsPage from '../routes/settings/+page.svelte';
import { answer, changes, gpu, SYSTEM } from './server';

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

  it('says what each card does, and switches one off', async () => {
    const full = gpu(2, { hold: 'waiting for memory on card 2: 1 GB are free' });
    let first = gpu(0, { busy: true });
    answer('GET /system', () => ({ ...SYSTEM, gpus: [first, full, gpu(3, { online: false })] }));
    answer('PUT /system/gpus/0', () => (first = gpu(0, { busy: true, enabled: false })));
    await systemStore.load();
    render(SettingsPage);
    expect(screen.getByText('Working')).toBeVisible();
    expect(screen.getByText('waiting for memory on card 2: 1 GB are free')).toBeVisible();
    expect(screen.getByText('Not running')).toBeVisible();
    expect(screen.getAllByText('Encodes Hevc, H264')).toHaveLength(3);
    const use = screen.getByRole('checkbox', { name: /Use card 0/ });
    expect(use).toBeChecked();
    await userEvent.click(use);
    expect(changes).toEqual([['PUT /system/gpus/0', { enabled: false }]]);
    await waitFor(() => expect(screen.getByText('Finishing its work')).toBeVisible());
    expect(use).not.toBeChecked();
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
