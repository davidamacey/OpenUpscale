import { readFileSync } from 'node:fs';
import { expect, it } from 'vitest';
import { areaAt, areaText, MIDDLE, MOST_SHOWN } from './photoArea';

const photo = { width: 4000, height: 3000 };

it('starts in the middle, as large as can be shown, and never larger than the photo', () => {
  expect(areaAt(photo, 2, MIDDLE)).toEqual({ x: 1488, y: 988, w: 1024, h: 1024 });
  expect(areaAt(photo, 4, MIDDLE)).toEqual({ x: 1744, y: 1244, w: 512, h: 512 });
  expect(areaAt({ width: 301, height: 3000 }, 2, MIDDLE)).toEqual({
    x: 0,
    y: 988,
    w: 301,
    h: 1024,
  });
});

it('stays inside the photo, on whole pixels', () => {
  expect(areaAt(photo, 2, { x: 0.3333, y: 0.5 })).toMatchObject({ x: 821, y: 988 });
  expect(areaAt(photo, 2, { x: 0, y: 1 })).toMatchObject({ x: 0, y: 1976 });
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
