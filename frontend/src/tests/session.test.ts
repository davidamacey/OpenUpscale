import { render, screen, waitFor } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { createRawSnippet } from 'svelte';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { api } from '#lib/api/index.js';
import { sessionStore } from '#lib/stores/session.svelte.js';
import Layout from '../routes/+layout.svelte';
import { answer, refuse } from './server';

vi.mock('$app/state', () => ({ page: { url: new URL('http://localhost/judge') } }));

const children = createRawSnippet(() => ({ render: () => '<p>Unsaved scores</p>' }));

beforeEach(() => {
  sessionStore.data = null;
  sessionStore.settled = false;
});

describe('the page shell', () => {
  it('locks the page when the session ends, and keeps what was on it', async () => {
    render(Layout, { children });
    const content = await screen.findByText('Unsaved scores');
    expect(content).toBeVisible();

    answer('GET /rounds/r1', () => refuse(401, 'please sign in'));
    await expect(api.round('r1')).rejects.toThrow('please sign in');
    expect(await screen.findByLabelText('Household passphrase')).toBeVisible();
    expect(content).toBeInTheDocument();
    expect(content).not.toBeVisible();

    answer('POST /session', () => undefined);
    await userEvent.type(screen.getByLabelText('Household passphrase'), 'a phrase');
    await userEvent.click(screen.getByRole('button', { name: 'Sign in' }));
    await waitFor(() => expect(content).toBeVisible());
  });

  it('opens the shortcut list once, and not on the sign-in page', async () => {
    render(Layout, { children });
    await screen.findByText('Unsaved scores');
    await userEvent.keyboard('?');
    await userEvent.keyboard('?');
    expect(screen.getAllByRole('dialog')).toHaveLength(1);
    await userEvent.click(screen.getByRole('button', { name: 'Close' }));

    const other = document.body.appendChild(document.createElement('dialog'));
    other.showModal();
    await userEvent.keyboard('?');
    expect(screen.queryByRole('dialog', { name: 'Keyboard shortcuts' })).toBeNull();
    other.remove();

    sessionStore.expired();
    await screen.findByLabelText('Household passphrase');
    await userEvent.keyboard('?');
    expect(screen.queryByRole('dialog')).toBeNull();
  });
});
