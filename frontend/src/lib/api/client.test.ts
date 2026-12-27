import { AxiosError, type AxiosResponse } from 'axios';
import { expect, it, vi } from 'vitest';
import { http, onSignedOut } from './client';

/** Every request from here on is refused with this status. */
function refuseWith(status: number): void {
  http.defaults.adapter = (config) => {
    const data = { detail: 'please sign in' };
    const response = { status, data, headers: {}, statusText: '', config } as AxiosResponse;
    return Promise.reject(new AxiosError('refused', '', config, null, response));
  };
}

it('tells the page when the session has ended, and still reports the error', async () => {
  const ended = vi.fn();
  onSignedOut(ended);
  refuseWith(401);
  await expect(http.get('/system')).rejects.toThrow('please sign in');
  expect(ended).toHaveBeenCalledOnce();
});

it.each([403, 503])('leaves status %i alone', async (status) => {
  const ended = vi.fn();
  onSignedOut(ended);
  refuseWith(status);
  await expect(http.get('/system')).rejects.toThrow('please sign in');
  expect(ended).not.toHaveBeenCalled();
});
