import { expect, it } from 'vitest';
import { bySign, fromInput, nameOf, signOf } from './files';

const file = (name: string, folder = '') =>
  Object.assign(new File(['12345'], name, { lastModified: 1000 }), {
    webkitRelativePath: folder && `${folder}/${name}`,
  });
const list = (...files: File[]) => files as unknown as FileList;

it('keeps the folders a file was chosen with, and leaves out what systems put there', () => {
  const chosen = fromInput(
    list(
      file('a.jpg', 'Trip/Day 1'),
      file('.DS_Store', 'Trip'),
      file('Thumbs.db', 'Trip'),
      file('a.jpg', 'Trip/.thumbnails'),
      file('b.jpg')
    )
  );
  expect(chosen.map(({ path }) => path)).toEqual(['Trip/Day 1/a.jpg', 'b.jpg']);
  expect(fromInput(null)).toEqual([]);
});

it('names an upload after the folder that holds all of it', () => {
  const trip = fromInput(list(file('a.jpg', 'Trip/Day 1'), file('b.jpg', 'Trip')));
  expect(nameOf(trip)).toBe('Trip');
  const loose = fromInput(list(file('c.jpg')));
  expect(nameOf(loose)).toBe('c.jpg');
  expect(nameOf([...trip, ...loose], new Date(2026, 0, 5, 13, 7))).toMatch(/5.*07/);
});

it('knows a file again by its name, size and time', () => {
  const [one] = fromInput(list(file('a.jpg', 'Trip')));
  const sent = { name: 'Trip/a.jpg', bytes: 5, modified_ms: 1000 } as Parameters<
    typeof bySign
  >[0][0];
  expect(bySign([sent]).get(signOf(one))).toBe(sent);
  expect(bySign([{ ...sent, modified_ms: 1001 }]).has(signOf(one))).toBe(false);
});
