import axios from 'axios';

export const http = axios.create({ baseURL: '/api', timeout: 30_000 });

/** FastAPI answers errors as `{detail}`: a string, or a list for request validation. */
function errorMessage(data: unknown, fallback: string): string {
  const { detail } = (data ?? {}) as { detail?: unknown };
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail)) return detail.map((v: { msg?: string }) => v.msg).join('; ');
  return fallback;
}

http.interceptors.response.use(
  (response) => response,
  (error) =>
    Promise.reject(new Error(errorMessage(error.response?.data, error.message ?? 'Request failed')))
);

export function errorText(err: unknown): string {
  return err instanceof Error ? err.message : 'Request failed';
}
