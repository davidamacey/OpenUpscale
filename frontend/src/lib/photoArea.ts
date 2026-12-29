/** The part of a photo that a preview or a round shows, in pixels of the upright source. */
import type { Area, PhotoScale } from './api/types';
import type { Size } from './viewer/size';

/** The most pixels a side of a result is shown with; a test compares it with the API. */
export const MOST_SHOWN = 2048;

/** The longest side of an area of the source. */
export const sideFor = (scale: PhotoScale): number => MOST_SHOWN / scale;

/** A point of a photo, as fractions of its width and height. */
export interface Point {
  x: number;
  y: number;
}
export const MIDDLE: Point = { x: 0.5, y: 0.5 };

const part = (length: number, centre: number, side: number): [number, number] => {
  const size = Math.min(length, side);
  const start = Math.round(centre * length - size / 2);
  return [Math.min(Math.max(start, 0), length - size), size];
};

/** As large as can be shown, around a point and inside the photo. */
export function areaAt({ width, height }: Size, scale: PhotoScale, centre: Point): Area {
  const [x, w] = part(width, centre.x, sideFor(scale));
  const [y, h] = part(height, centre.y, sideFor(scale));
  return { x, y, w, h };
}

/** The area itself, or its middle when the scale leaves no room for all of it. */
export function fitted(area: Area, scale: PhotoScale): Area {
  const inner = areaAt({ width: area.w, height: area.h }, scale, MIDDLE);
  return { ...inner, x: area.x + inner.x, y: area.y + inner.y };
}

export const areaText = ({ x, y, w, h }: Area): string => [x, y, w, h].join();
