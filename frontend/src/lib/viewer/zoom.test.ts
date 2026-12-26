import { describe, expect, it } from 'vitest';
import { FIT, MAX_SCALE, panBy, zoomAt } from './zoom';

describe('zoom', () => {
  it('keeps the point under the pointer in place', () => {
    const zoom = zoomAt(FIT, 4, 0.25, 0.75);
    // The picture point at (0.25, 0.75) is still drawn there.
    expect(zoom.x + 0.25 * zoom.scale).toBeCloseTo(0.25);
    expect(zoom.y + 0.75 * zoom.scale).toBeCloseTo(0.75);
  });

  it('never pans past an edge or zooms past the limits', () => {
    const zoom = zoomAt(FIT, 2);
    expect(panBy(zoom, 5, -5)).toEqual({ scale: 2, x: 0, y: -1 });
    expect(zoomAt(zoom, 0.1)).toEqual(FIT);
    expect(zoomAt(zoom, 1000).scale).toBe(MAX_SCALE);
  });
});
