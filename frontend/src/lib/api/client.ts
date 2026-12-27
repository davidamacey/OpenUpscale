import axios from 'axios';

export const http = axios.create({ baseURL: '/api', timeout: 30_000 });

/** FastAPI answers errors as `{detail}`: a string, or a list for request validation. */
function errorMessage(data: unknown, fallback: string): string {
  const { detail } = (data ?? {}) as { detail?: unknown };
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail)) return detail.map((v: { msg?: string }) => v.msg).join('; ');
  return fallback;
}

let signedOut = (): void => undefined;

/** Sets what happens when an answer asks for sign-in; the caller still gets the error. */
export function onSignedOut(handler: () => void): void {
  signedOut = handler;
}

http.interceptors.response.use(undefined, (error) => {
  if (error.response?.status === 401) signedOut();
  return Promise.reject(
    new Error(errorMessage(error.response?.data, error.message ?? 'Request failed'))
  );
});

export function errorText(err: unknown): string {
  return err instanceof Error ? err.message : 'Request failed';
}
