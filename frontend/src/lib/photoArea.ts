/** The part of a photo that a preview or a round shows, in pixels of the upright source. */
import type { Area, PhotoScale } from './api/types';
import type { Size } from './viewer/size';

/** The most pixels a side of a result is shown with; a test compares it with the API. */
export const MOST_SHOWN = 2048;

/** The longest side of an area of the source. */
export const sideFor = (scale: PhotoScale): number => MOST_SHOWN / scale;

const clamp = (value: number, most: number) => Math.min(Math.max(Math.round(value), 0), most);

/** As large as can be shown, around the middle of `within`. */
function centred(within: Area, side: number): Area {
  const w = Math.min(within.w, side);
  const h = Math.min(within.h, side);
  return {
    x: within.x + Math.floor((within.w - w) / 2),
    y: within.y + Math.floor((within.h - h) / 2),
    w,
    h,
  };
}

export const middleOf = ({ width, height }: Size, scale: PhotoScale): Area =>
  centred({ x: 0, y: 0, w: width, h: height }, sideFor(scale));

/** The area itself, or its middle when the scale leaves no room for all of it. */
export const fitted = (area: Area, scale: PhotoScale): Area => centred(area, sideFor(scale));

export const moved = (area: Area, photo: Size, dx: number, dy: number): Area => ({
  ...area,
  x: clamp(area.x + dx, photo.width - area.w),
  y: clamp(area.y + dy, photo.height - area.h),
});

export const areaText = ({ x, y, w, h }: Area): string => [x, y, w, h].join();
