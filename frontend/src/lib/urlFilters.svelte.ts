import { goto } from '$app/navigation';
import { resolve } from '$app/paths';
import { page } from '$app/state';
import { readFilters, withFilter, type Choices, type Filters } from '#lib/filters.js';

type ListPath = '/videos' | '/photos' | '/judge' | '/queue' | '/models';

/** A list's search and filters. The address holds them, so a reload or a shared link shows the same list. */
export class UrlFilters<C extends Choices> {
  readonly #path: ListPath;
  readonly #known: C;
  readonly values: Filters<C> = $derived.by(() => readFilters(page.url.searchParams, this.#known));
  readonly any = $derived(Object.keys(this.values).length > 0);

  constructor(path: ListPath, known: C) {
    this.#path = path;
    this.#known = known;
  }

  set = (name: Extract<keyof C, string>, value: string): void => {
    const query = withFilter(page.url.search, name, value);
    // The same history entry, and the focus stays: Back leaves the page instead of undoing one letter at a time.
    void goto(resolve(`${this.#path}${query}`), { replace: true, reset: false });
  };
}
