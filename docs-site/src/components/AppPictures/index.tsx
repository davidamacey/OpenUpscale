import type {ReactNode} from 'react';
import Link from '@docusaurus/Link';
import useBaseUrl from '@docusaurus/useBaseUrl';

import styles from './styles.module.css';

const pages = [
  {
    file: 'videos.webp',
    title: 'Pick a video and choose how',
    to: '/web-app/overview',
    alt: 'The Videos page: a cartoon is chosen from a folder, with its size, options and the queue button beside it',
  },
  {
    file: 'queue.webp',
    title: 'Queue videos and photos together',
    to: '/web-app/queue',
    alt: 'The Queue page: three photos and a video run on one card, and another video waits',
  },
  {
    file: 'judge.webp',
    title: 'Judge models without their names',
    to: '/web-app/judging',
    alt: 'A blind round: the original photograph beside versions called A, B and C',
  },
];

/** Pictures of the real app; docs/licences.md names whose films and photographs they show. */
export default function AppPictures(): ReactNode {
  const folder = useBaseUrl('/img/app/');

  return (
    <>
      <figure className={styles.walk}>
        <picture>
          <source media="(prefers-reduced-motion: reduce)" srcSet={`${folder}upscale-a-photo-still.webp`} />
          <img
            src={`${folder}upscale-a-photo.gif`}
            width={1000}
            height={667}
            loading="lazy"
            alt="A photo is uploaded, set to 4x, previewed beside a plain resize, queued, and compared with its original"
          />
        </picture>
        <figcaption>
          <Link to="/photos#in-the-web-app">A photo from upload to result</Link>, with the waiting cut out.
        </figcaption>
      </figure>
      <div className={styles.pages}>
        {pages.map((page) => (
          <Link key={page.file} className={styles.page} to={page.to}>
            <img src={folder + page.file} width={2880} height={1800} loading="lazy" alt={page.alt} />
            <strong>{page.title}</strong>
          </Link>
        ))}
      </div>
      <p className={styles.credits}>
        Shown: Big Buck Bunny (c) copyright 2008, Blender Foundation,{' '}
        <a href="https://www.bigbuckbunny.org">www.bigbuckbunny.org</a>,{' '}
        <a href="https://creativecommons.org/licenses/by/3.0/">CC BY 3.0</a>, an excerpt, reduced and encoded again; A
        Trip Down Market Street, Miles Brothers, 1906; photographs by Russell Lee and Frances Benjamin Johnston,
        Library of Congress. <Link to="/operations/licences#pictures-on-the-documentation-site">All sources</Link>.
      </p>
    </>
  );
}
