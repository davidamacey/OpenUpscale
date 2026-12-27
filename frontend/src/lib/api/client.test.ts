import axios, { AxiosError, type AxiosResponse } from 'axios';
import { expect, it, vi } from 'vitest';
import { onUnauthorized } from './client';

/** A client whose server always answers with this status. */
function answering(status: number) {
  return axios.create({
    adapter: (config) => {
      const response = { status, data: {}, headers: {}, statusText: '', config } as AxiosResponse;
      return status < 400
        ? Promise.resolve(response)
        : Promise.reject(new AxiosError('refused', '', config, null, response));
    },
  });
}

it('tells the page when the session has ended, and still reports the error', async () => {
  const ended = vi.fn();
  const http = answering(401);
  onUnauthorized(http, ended);
  await expect(http.get('/system')).rejects.toThrow('refused');
  expect(ended).toHaveBeenCalledOnce();
});

it.each([200, 403, 503])('leaves status %i alone', async (status) => {
  const ended = vi.fn();
  const http = answering(status);
  onUnauthorized(http, ended);
  await http.get('/system').catch(() => undefined);
  expect(ended).not.toHaveBeenCalled();
});
