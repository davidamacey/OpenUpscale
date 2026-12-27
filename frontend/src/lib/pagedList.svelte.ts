import type { Page } from '#lib/api/types.js';
import { append, idsOf, overlay } from '#lib/pages.js';

/** For a list whose newest items still change: which ones do, and how to ask for one of them. */
interface Live<T> {
  active: (item: T) => boolean;
  one: (id: string) => Promise<T>;
}

/** A list the API serves a page at a time, newest first, each item on it once. */
export class PagedList<T> {
  items = $state.raw<T[]>([]);
  cursor = $state<string | null>(null);
  loading = $state(false);

  #fetch: (cursor: string | null) => Promise<Page<T>>;
  #id: (item: T) => string;
  #live?: Live<T>;
  /** Counts how often the list began again, so that a page asked for before that is dropped. */
  #begun = 0;

  constructor(
    fetch: (cursor: string | null) => Promise<Page<T>>,
    id: (item: T) => string,
    live?: Live<T>
  ) {
    this.#fetch = fetch;
    this.#id = id;
    this.#live = live;
  }

  /** Something on the list will change by itself. */
  get active(): boolean {
    return this.#live !== undefined && this.items.some(this.#live.active);
  }

  /** The next page; the first one when nothing is shown yet. Does nothing while one is on its way. */
  more = async (): Promise<void> => {
    if (this.loading) return;
    this.loading = true;
    const begun = this.#begun;
    try {
      const page = await this.#fetch(this.cursor);
      if (begun !== this.#begun) return;
      this.items = append(this.items, page.items, this.#id);
      this.cursor = page.next_cursor;
    } finally {
      if (begun === this.#begun) this.loading = false;
    }
  };

  /** Begins again, for another search. What is shown stays until the answer; only the last search counts. */
  restart = (): Promise<void> => this.#begin(0);

  /** Asks again for as much as is shown, for a list whose order or members change. */
  reload = (): Promise<void> => this.#begin(this.items.length);

  async #begin(atLeast: number): Promise<void> {
    const begun = ++this.#begun;
    this.loading = true;
    try {
      let items: T[] = [];
      let cursor: string | null = null;
      do {
        const page: Page<T> = await this.#fetch(cursor);
        if (begun !== this.#begun) return;
        items = append(items, page.items, this.#id);
        cursor = page.next_cursor;
      } while (cursor && items.length < atLeast);
      this.items = items;
      this.cursor = cursor;
    } finally {
      if (begun === this.#begun) this.loading = false;
    }
  }

  /** What is new or has changed since the last time. */
  async refresh(): Promise<void> {
    const begun = this.#begun;
    const page = await this.#fetch(null);
    if (begun !== this.#begun) return;
    const first = idsOf(page.items, this.#id);
    if (page.next_cursor && !this.items.some((item) => first.has(this.#id(item)))) {
      // More new items than one page holds: begin again, or those in between would be left out.
      this.#begun += 1;
      this.loading = false;
      this.items = page.items;
      this.cursor = page.next_cursor;
      return;
    }
    const live = this.#live;
    const older = live
      ? this.items.filter((item) => live.active(item) && !first.has(this.#id(item)))
      : [];
    const asked = await Promise.all(older.map((item) => live!.one(this.#id(item))));
    if (begun === this.#begun) this.update([...page.items, ...asked]);
  }

  /** Puts items the page already has an answer for on the list. */
  update(fresh: T[]): void {
    this.items = overlay(this.items, fresh, this.#id);
  }
}
