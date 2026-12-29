import {useState, type CSSProperties, type ReactNode} from 'react';
import useBaseUrl from '@docusaurus/useBaseUrl';

import styles from './styles.module.css';

/*
 * One part of one photograph, enlarged twice: by a plain resize and by the model, split where the reader puts
 * the line. Both pictures are real output (static/img/samples/); the plain one lies on top and is cut off.
 */

const START = 50;

export default function BeforeAfter(): ReactNode {
  const [split, setSplit] = useState(START);
  const plain = useBaseUrl('/img/samples/plain-resize.jpg');
  const model = useBaseUrl('/img/samples/x4plus.jpg');

  return (
    <figure className={styles.figure}>
      <div className={styles.frame} style={{'--split': `${split}%`} as CSSProperties}>
        <img
          src={model}
          width={960}
          height={812}
          alt="A thermometer and posters in a photograph from 1940, enlarged by x4plus: sharp numbers and lines"
        />
        <img className={styles.plain} src={plain} alt="The same part enlarged by a plain resize: soft and grainy" />
        <span className={`${styles.label} ${styles.left}`}>Plain resize</span>
        <span className={`${styles.label} ${styles.right}`}>x4plus, 4x</span>
        <span className={styles.line} aria-hidden="true" />
        <input
          className={styles.slider}
          type="range"
          min={0}
          max={100}
          value={split}
          onChange={(event) => setSplit(Number(event.target.value))}
          aria-label="Compare the two pictures"
          aria-valuetext={`${split}% plain resize, ${100 - split}% x4plus`}
        />
      </div>
      <figcaption className={styles.caption}>
        Drag the line. A part of one photograph, enlarged 4x; the smallest lettering still comes out wrong. Photograph:
        Louise Rosskam, FSA/OWI Collection,{' '}
        <a href="https://www.loc.gov/item/2017764717/">Library of Congress</a> (no known restrictions).
      </figcaption>
    </figure>
  );
}
