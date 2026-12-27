import { describe, expect, it } from 'vitest';
import type { Page } from './api/types';
import { PagedList } from './pagedList.svelte';

type Item = { id: string; status: string };
const items = (...names: string[]): Item[] =>
  names.map((name) => ({
    id: name.replace('*', ''),
    status: name.includes('*') ? 'busy' : 'done',
  }));
const shown = (list: PagedList<Item>) => list.items.map((i) => `${i.id}:${i.status}`);

/** A server holding `all`, newest first, that hands out pages of two. */
function setup(...names: string[]) {
  const server = {
    all: items(...names),
    asked: [] as (string | null)[],
    /** Older pages arrive only after this. */
    slow: Promise.resolve(),
  };
  const list = new PagedList<Item>(
    async (cursor): Promise<Page<Item>> => {
      server.asked.push(cursor);
      const start = cursor ? server.all.findIndex((i) => i.id === cursor) + 1 : 0;
      const page = server.all.slice(start, start + 2);
      const last = start + 2 >= server.all.length;
      if (cursor) await server.slow;
      return { items: page, next_cursor: last ? null : page[1].id };
    },
    (item) => item.id,
    {
      active: (item) => item.status === 'busy',
      one: async (id) => server.all.find((i) => i.id === id)!,
    }
  );
  return { server, list };
}

describe('PagedList', () => {
  it('asks for a page once, however often it is told to', async () => {
    const { server, list } = setup('c', 'b', 'a');
    await list.more();
    await Promise.all([list.more(), list.more()]);
    expect(shown(list)).toEqual(['c:done', 'b:done', 'a:done']);
    expect(server.asked).toEqual([null, 'b']);
    expect(list.cursor).toBeNull();
  });

  it('updates known items in place, puts new ones first and keeps older pages', async () => {
    const { server, list } = setup('c*', 'b', 'a*');
    await list.refresh();
    await list.more();
    expect(list.active).toBe(true);
    server.all = items('d', 'c', 'b', 'a');
    await list.refresh();
    expect(shown(list)).toEqual(['d:done', 'c:done', 'b:done', 'a:done']);
    expect(list.active).toBe(false);
  });

  it('begins again when a page does not reach what is shown, so that nothing is left out', async () => {
    const { server, list } = setup('a');
    await list.refresh();
    server.all = items('e', 'd', 'c', 'b', 'a');
    await list.refresh();
    expect(shown(list)).toEqual(['e:done', 'd:done']);
    await list.more();
    await list.more();
    expect(shown(list)).toEqual(['e:done', 'd:done', 'c:done', 'b:done', 'a:done']);
  });

  it('drops an older page that arrives after the list began again', async () => {
    const { server, list } = setup('c', 'b', 'a');
    await list.refresh();
    let arrive = () => {};
    server.slow = new Promise((resolve) => (arrive = resolve));
    const late = list.more();
    server.all = items('f', 'e', 'd', 'c', 'b', 'a');
    await list.refresh();
    arrive();
    await late;
    expect(shown(list)).toEqual(['f:done', 'e:done']);
    await list.more();
    expect(shown(list)).toEqual(['f:done', 'e:done', 'd:done', 'c:done']);
  });

  it('never shows an item twice, which would break the page', async () => {
    const { server, list } = setup('c', 'b', 'a');
    await list.more();
    server.all = items('c', 'b', 'b', 'a');
    await list.more();
    expect(shown(list)).toEqual(['c:done', 'b:done', 'a:done']);
  });

  it('asks again for as much as is shown when the order changes', async () => {
    const { server, list } = setup('d', 'c', 'b', 'a');
    await list.more();
    await list.more();
    server.all = items('a', 'd', 'b', 'x', 'y');
    await list.reload();
    expect(shown(list)).toEqual(['a:done', 'd:done', 'b:done', 'x:done']);
    expect(list.cursor).toBe('x');
  });

  it('drops an older page that arrives after another search began', async () => {
    const { server, list } = setup('d', 'c', 'b', 'a');
    await list.more();
    let arrive = () => {};
    server.slow = new Promise((resolve) => (arrive = resolve));
    const older = list.more();
    server.all = items('x');
    await list.restart();
    arrive();
    await older;
    expect(shown(list)).toEqual(['x:done']);
    expect([list.cursor, list.loading]).toEqual([null, false]);
  });
});
