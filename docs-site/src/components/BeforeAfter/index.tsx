import type {ReactNode} from 'react';

import styles from './styles.module.css';

/*
 * A drawn scene, split down the middle. The left half is the same shapes sampled on a coarse grid, the way a
 * small picture looks when it is shown large. It is an illustration, not output of any model.
 */

const WIDTH = 320;
const HEIGHT = 240;
const CELL = 8;

type Point = [number, number];

type Shape =
  | {kind: 'polygon'; color: string; points: Point[]}
  | {kind: 'circle'; color: string; x: number; y: number; r: number};

const box = (color: string, x: number, y: number, w: number, h: number): Shape => ({
  kind: 'polygon',
  color,
  points: [
    [x, y],
    [x + w, y],
    [x + w, y + h],
    [x, y + h],
  ],
});

// Back to front.
const scene: Shape[] = [
  box('#8cc8ee', 0, 0, WIDTH, HEIGHT),
  {kind: 'circle', color: '#ffd166', x: 252, y: 54, r: 27},
  {kind: 'polygon', color: '#6f8fb8', points: [[0, 158], [78, 82], [150, 146], [224, 96], [320, 170], [320, 240], [0, 240]]},
  {kind: 'polygon', color: '#3f8a58', points: [[0, 180], [96, 150], [206, 186], [320, 158], [320, 240], [0, 240]]},
  box('#f4ead8', 108, 130, 100, 68),
  {kind: 'polygon', color: '#c4503c', points: [[96, 132], [158, 86], [220, 132]]},
  box('#5b3b2e', 147, 160, 23, 38),
  box('#2c5a86', 118, 146, 20, 20),
  box('#2c5a86', 179, 146, 20, 20),
  // Fine lines, which a small picture loses first.
  box('#f4ead8', 127, 146, 2, 20),
  box('#f4ead8', 118, 155, 20, 2),
  box('#f4ead8', 188, 146, 2, 20),
  box('#f4ead8', 179, 155, 20, 2),
  box('#6b4a33', 60, 164, 9, 34),
  {kind: 'circle', color: '#23603f', x: 64, y: 150, r: 28},
  box('#f4ead8', 0, 213, WIDTH, 3),
  ...Array.from({length: 23}, (_, i) => box('#f4ead8', 4 + 14 * i, 205, 4, 20)),
];

const frontToBack = [...scene].reverse();

function covers(shape: Shape, x: number, y: number): boolean {
  if (shape.kind === 'circle') return (x - shape.x) ** 2 + (y - shape.y) ** 2 <= shape.r ** 2;
  // Ray casting: an odd number of edges to the right of the point means inside.
  return shape.points.reduce((inside, [ax, ay], i) => {
    const [bx, by] = shape.points[(i + 1) % shape.points.length];
    const crosses = ay > y !== by > y && x < ax + ((y - ay) / (by - ay)) * (bx - ax);
    return crosses ? !inside : inside;
  }, false);
}

/** The average colour of a cell, from a few samples of it. */
function cellColor(left: number, top: number): string {
  const offsets = [1 / 6, 1 / 2, 5 / 6].map((part) => part * CELL);
  const sum = [0, 0, 0];
  for (const dx of offsets) {
    for (const dy of offsets) {
      const hit = frontToBack.find((shape) => covers(shape, left + dx, top + dy)) ?? scene[0];
      sum.forEach((_, channel) => {
        sum[channel] += parseInt(hit.color.slice(1 + 2 * channel, 3 + 2 * channel), 16);
      });
    }
  }
  return `rgb(${sum.map((total) => Math.round(total / offsets.length ** 2)).join(' ')})`;
}

const cells = Array.from({length: WIDTH / 2 / CELL}, (_, column) =>
  Array.from({length: HEIGHT / CELL}, (__, row) => ({x: column * CELL, y: row * CELL})),
).flat();

export default function BeforeAfter(): ReactNode {
  return (
    <figure className={styles.figure}>
      <div
        className={styles.frame}
        role="img"
        aria-label="A drawing of a house, a tree and hills, split down the middle: blocky on the left, sharp on the right">
        <svg viewBox={`0 0 ${WIDTH} ${HEIGHT}`} aria-hidden="true">
          <g shapeRendering="crispEdges">
            {cells.map(({x, y}) => (
              // A little wider than the cell, so that no seam shows between two of them.
              <rect key={`${x}-${y}`} x={x} y={y} width={CELL + 0.5} height={CELL + 0.5} fill={cellColor(x, y)} />
            ))}
          </g>
          <svg x={WIDTH / 2} width={WIDTH / 2} height={HEIGHT} viewBox={`${WIDTH / 2} 0 ${WIDTH / 2} ${HEIGHT}`}>
            {scene.map((shape, i) =>
              shape.kind === 'circle' ? (
                <circle key={i} cx={shape.x} cy={shape.y} r={shape.r} fill={shape.color} />
              ) : (
                <polygon key={i} points={shape.points.join(' ')} fill={shape.color} />
              ),
            )}
          </svg>
          <line x1={WIDTH / 2} y1="0" x2={WIDTH / 2} y2={HEIGHT} stroke="#fff" strokeWidth="2" />
        </svg>
        <span className={`${styles.label} ${styles.before}`}>Before</span>
        <span className={`${styles.label} ${styles.after}`}>After</span>
      </div>
      <figcaption className={styles.caption}>A drawing, not a sample of output.</figcaption>
    </figure>
  );
}
