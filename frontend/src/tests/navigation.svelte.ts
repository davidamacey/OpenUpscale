/** Stands in for `$app/state` and `$app/navigation`: an address bar without a router. */
import { SvelteURL } from 'svelte/reactivity';

export const page = $state({ url: new SvelteURL('http://localhost/') });

/** Every address the page went to, with how. */
export const visits: [string, object | undefined][] = [];

export async function goto(url: string, options?: { shallow?: boolean }): Promise<void> {
  const next = new SvelteURL(url, page.url);
  visits.push([next.pathname + next.search, options]);
  // As the router: a shallow address goes to `page.shallow` instead.
  if (!options?.shallow) page.url = next;
}

export function openAt(address: string): void {
  visits.length = 0;
  page.url = new SvelteURL(address, 'http://localhost');
}
