/**
 * Zoom and pan shared by every pane. `x` and `y` are the picture's top left corner as a fraction of
 * the pane, so panes of different pixel sizes show the same part of the picture.
 */
export interface Zoom {
  scale: number;
  x: number;
  y: number;
}

export const FIT: Zoom = { scale: 1, x: 0, y: 0 };
export const MAX_SCALE = 16;

const clamp = (value: number, low: number, high: number) => Math.min(Math.max(value, low), high);

/** The picture always covers the pane. */
function held(scale: number, x: number, y: number): Zoom {
  return { scale, x: clamp(x, 1 - scale, 0), y: clamp(y, 1 - scale, 0) };
}

/** Zoom by `factor`, keeping the point (`px`, `py`) of the pane where it is. */
export function zoomAt(zoom: Zoom, factor: number, px = 0.5, py = 0.5): Zoom {
  const scale = clamp(zoom.scale * factor, 1, MAX_SCALE);
  const ratio = scale / zoom.scale;
  return held(scale, px - (px - zoom.x) * ratio, py - (py - zoom.y) * ratio);
}

/** Move by a fraction of the pane. */
export function panBy(zoom: Zoom, dx: number, dy: number): Zoom {
  return held(zoom.scale, zoom.x + dx, zoom.y + dy);
}

/** For an element with `transform-origin: 0 0`, the size of the pane. */
export const zoomTransform = (zoom: Zoom) =>
  `translate(${zoom.x * 100}%, ${zoom.y * 100}%) scale(${zoom.scale})`;
