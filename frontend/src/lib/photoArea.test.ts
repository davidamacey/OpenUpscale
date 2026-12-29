import { readFileSync } from 'node:fs';
import { expect, it } from 'vitest';
import { areaText, middleOf, MOST_SHOWN, moved } from './photoArea';

const photo = { width: 4000, height: 3000 };

it('starts in the middle, as large as can be shown, and never larger than the photo', () => {
  expect(middleOf(photo, 2)).toEqual({ x: 1488, y: 988, w: 1024, h: 1024 });
  expect(middleOf(photo, 4)).toEqual({ x: 1744, y: 1244, w: 512, h: 512 });
  expect(middleOf({ width: 301, height: 3000 }, 2)).toEqual({ x: 0, y: 988, w: 301, h: 1024 });
});

it('stays inside the photo, on whole pixels', () => {
  const area = middleOf(photo, 2);
  expect(moved(area, photo, -10.4, 20.6)).toEqual({ ...area, x: 1478, y: 1009 });
  expect(moved(area, photo, -9999, 9999)).toEqual({ ...area, x: 0, y: 1976 });
});

it('is written as the api reads it', () => {
  expect(areaText({ x: 1, y: 2, w: 3, h: 4 })).toBe('1,2,3,4');
});

it('has the limit of the api', () => {
  const schemas = readFileSync(
    new URL('../../../backend/app/schemas_photos.py', import.meta.url),
    'utf-8'
  );
  expect(schemas).toContain(`\nMAX_SHOWN_PIXELS = ${MOST_SHOWN}\n`);
});
