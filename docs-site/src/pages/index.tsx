import type {ReactNode} from 'react';
import Link from '@docusaurus/Link';
import useDocusaurusContext from '@docusaurus/useDocusaurusContext';
import CodeBlock from '@theme/CodeBlock';
import Heading from '@theme/Heading';
import Layout from '@theme/Layout';

import AppPictures from '../components/AppPictures';
import BeforeAfter from '../components/BeforeAfter';
import styles from './index.module.css';

const photoCommand = './openupscale.sh photo ~/Pictures/2004';

/** Every claim about photos that this page makes, so that each can be checked against the program. */
const photos = {
  headline: 'Old videos and photos, sharper and bigger',
  lead: 'OpenUpscale upscales old TV shows, films, home videos and photos on your own NVIDIA graphics card. One script or a web app, no accounts.',
  rows: [
    {
      name: 'photo',
      text: 'A photo or a folder of them, 2x or 4x. Takes JPEG, PNG, TIFF, WebP, AVIF and HEIC; writes JPEG, PNG or TIFF. Colours and date taken are kept.',
      example: photoCommand,
      to: '/photos',
    },
    {
      name: 'web app',
      text: 'Videos and Photos each have a section. Add photos by upload or from a folder.',
      example: './openupscale.sh start',
      to: '/web-app/overview',
    },
  ],
};

interface Row {
  name: string;
  text: string;
  example: string;
  to: string;
}

const videoRows: Row[] = [
  {
    name: 'preview',
    text: 'Try 30 seconds first. You get a side-by-side picture: plain resize on the left, the model on the right.',
    example: './openupscale.sh preview "episode.avi"',
    to: '/getting-started/first-upscale',
  },
  {
    name: 'upscale',
    text: 'A file or a whole show, to 480, 720, 1080 or 2160 lines. Motion is repaired; sound, subtitles and chapters are copied.',
    example: './openupscale.sh upscale "My Show/"',
    to: '/command-line/upscaling',
  },
  {
    name: 'compare',
    text: 'A blind test of several models on one excerpt, named A, B and C at random.',
    example: './openupscale.sh compare "episode.avi"',
    to: '/command-line/compare',
  },
  {
    name: 'web app',
    text: 'Browse your media, preview, judge models blind and queue upscales.',
    example: './openupscale.sh start',
    to: '/web-app/overview',
  },
];

const promises = [
  {
    title: 'Originals are never changed',
    text: 'Source files are only read. Results are written to an output folder, never into your media folders.',
  },
  {
    title: 'It runs on your own machine',
    text: 'Your graphics card does the work. There are no accounts, and nothing leaves your machine.',
  },
  {
    title: 'Models are compared honestly',
    text: 'A blind round shows several models as A, B and C. You rank them before you see which is which.',
  },
  {
    title: 'A stopped run resumes',
    text: 'Run the same folder again and finished files are skipped.',
  },
];

const reading = [
  {title: 'Requirements', to: '/getting-started/requirements', text: 'Can your machine do it?'},
  {title: 'Install', to: '/getting-started/install', text: 'Setup, its options and updates.'},
  {title: 'Choosing a model', to: '/models/choosing', text: 'Which one suits your material.'},
  {title: 'Troubleshooting', to: '/operations/troubleshooting', text: 'When something is not working.'},
  {title: 'Release notes', to: '/development/release-notes', text: 'What each version holds.'},
  {title: 'All documentation', to: '/intro', text: 'Start at the introduction.'},
];

function Rows({rows}: {rows: Row[]}): ReactNode {
  return (
    <div>
      {rows.map((row) => (
        <Link key={row.name} className={styles.row} to={row.to}>
          <span className={styles.rowName}>{row.name}</span>
          <span>{row.text}</span>
          <code className={styles.rowExample}>{row.example}</code>
        </Link>
      ))}
    </div>
  );
}

export default function Home(): ReactNode {
  const {siteConfig} = useDocusaurusContext();
  const setupUrl = `https://raw.githubusercontent.com/${siteConfig.organizationName}/${siteConfig.projectName}/main/setup-openupscale.sh`;

  return (
    <Layout description={photos.lead}>
      <header className={styles.hero}>
        <div className={styles.heroInner}>
          <div>
            <Heading as="h1" className={styles.title}>
              {photos.headline}
            </Heading>
            <p className={styles.lead}>{photos.lead}</p>
            <div className={styles.actions}>
              <Link className={styles.primary} to="/getting-started/install">
                Get started
              </Link>
              <Link className={styles.secondary} to="/intro">
                Read the docs
              </Link>
            </div>
          </div>
          <div>
            <BeforeAfter />
            <div className={styles.commands}>
              <code>./openupscale.sh upscale "episode.avi"</code>
              <code>{photoCommand}</code>
            </div>
          </div>
        </div>
      </header>

      <main>
        <section className={styles.section} id="the-web-app">
          <Heading as="h2">The web app</Heading>
          <AppPictures />
        </section>

        <section className={styles.section}>
          <Heading as="h2">Made for recordings you cannot make again</Heading>
          <div className={styles.promises}>
            {promises.map((promise) => (
              <div key={promise.title}>
                <Heading as="h3">{promise.title}</Heading>
                <p>{promise.text}</p>
              </div>
            ))}
          </div>
        </section>

        <section className={styles.band} id="what-it-does">
          <div className={styles.section}>
            <Heading as="h2">What you can do</Heading>
            <Heading as="h3" className={styles.group}>
              Videos
            </Heading>
            <Rows rows={videoRows} />
            <Heading as="h3" className={styles.group}>
              Photos
            </Heading>
            <Rows rows={photos.rows} />
          </div>
        </section>

        <section className={styles.section}>
          <Heading as="h2">Install with one command</Heading>
          <div className={styles.install}>
            <div>
              <p>
                Needs Linux, an NVIDIA graphics card, Docker with the NVIDIA Container Toolkit, ffmpeg and curl. See the{' '}
                <Link to="/getting-started/requirements">requirements</Link>.
              </p>
              <CodeBlock language="bash">{`curl -fsSL ${setupUrl} | bash`}</CodeBlock>
              <p>
                Setup checks your machine, asks a few questions, downloads the images and models, and starts the app.
                Nothing is built. Run it again to update.
              </p>
            </div>
            <div>
              <p>
                Then open <code>http://127.0.0.1:5480</code>, or try a file from the command line.
              </p>
              <CodeBlock language="bash">{'cd openupscale\n./openupscale.sh preview "episode.avi"'}</CodeBlock>
              <p>
                There is no sign-in until you turn it on, so the page listens on your own machine only.{' '}
                <Link to="/web-app/access">Who can open it</Link>.
              </p>
            </div>
          </div>
        </section>

        <section className={styles.band} id="where-to-go">
          <div className={styles.section}>
            <Heading as="h2">Read on</Heading>
            <div className={styles.reading}>
              {reading.map((entry) => (
                <Link key={entry.to} className={styles.readingItem} to={entry.to}>
                  <strong>{entry.title}</strong>
                  <span>{entry.text}</span>
                </Link>
              ))}
            </div>
            <p className={styles.early}>
              This is an early version. Try a preview on your own material before a long run, and read{' '}
              <Link to="/development/untested">what is untested</Link>.
            </p>
          </div>
        </section>
      </main>
    </Layout>
  );
}
