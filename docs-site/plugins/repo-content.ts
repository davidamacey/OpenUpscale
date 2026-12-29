/**
 * Puts text that already lives in the repository into pages, so that nothing is written twice. A page asks for it
 * with a comment on a line of its own:
 *
 *   <!-- include: docs/usage.md -->             a whole document, without its title
 *   <!-- include: docs/usage.md#the-queue -->   one section, without its heading
 *   <!-- include: docs/usage.md#web-app lead -->   the same, up to its first subheading
 *   <!-- include-if-present: docs/<name>.md --> a whole document as one section, or nothing when there is no such file
 *   <!-- generate: models|weights|settings|routes|help -->   made from the file that the program itself reads
 *
 * A file or section that is gone fails the build. Links in included text go to the page that shows their target, or
 * else to the file on GitHub; a picture under docs-site/static/ is shown from the site. Docusaurus calls this for
 * every page:
 * https://docusaurus.io/docs/api/docusaurus-config#markdown
 */
import {existsSync, readdirSync, readFileSync} from 'node:fs';
import path from 'node:path';

import {createSlugger} from '@docusaurus/utils';

import {siteConfig} from '../site.config';
import {generators} from './generators';

const SITE = path.resolve(__dirname, '..');
const REPO = path.resolve(SITE, '..');
const PAGES = path.join(SITE, 'docs');
const STATIC = 'docs-site/static/';

const DIRECTIVE = /^<!-- (include|include-if-present|generate): ([^\s#]+)(?:#(\S+))?( lead)? -->$/;
const LINK = /(!?\[[^\]]*\])\(([^)\s#]*)(#[^)\s]*)?\)/g;

interface Line {
  text: string;
  /** Heading level; 0 for any other line. */
  level: number;
  slug: string;
  fenced: boolean;
}

function parse(markdown: string): Line[] {
  const slugger = createSlugger();
  let fence = '';
  return markdown.split('\n').map((text) => {
    const mark = /^\s*(```|~~~)/.exec(text)?.[1];
    const fenced = Boolean(fence || mark);
    if (mark) fence = fence ? (mark === fence ? '' : fence) : mark;
    const heading = fenced ? null : /^(#{1,6}) (.+)$/.exec(text);
    return {
      text,
      fenced,
      level: heading ? heading[1].length : 0,
      slug: heading ? slugger.slug(heading[2].replaceAll('`', '')) : '',
    };
  });
}

/** Moves every heading by the same number of levels. */
const shift = (lines: Line[], by: number): Line[] =>
  lines.map((line) =>
    line.level ? {...line, text: '#'.repeat(line.level + by) + line.text.slice(line.level)} : line,
  );

function select(file: string, section?: string, leadOnly = false): Line[] {
  const lines = parse(readFileSync(path.join(REPO, file), 'utf8'));
  if (!section) return lines.filter((line) => line.level !== 1);
  const from = lines.findIndex((line) => line.slug === section);
  if (from < 0) throw new Error(`${file} has no section #${section}`);
  const {level} = lines[from];
  const after = lines.slice(from + 1);
  const to = after.findIndex((line) => line.level && (leadOnly || line.level <= level));
  // The first headings below it become the page's second level, as the title of the page is the first.
  return shift(to < 0 ? after : after.slice(0, to), 1 - level);
}

interface Place {
  page: string;
  file: string;
  /** Headings of the file that the page shows. */
  shown: Set<string>;
  /** The section that the page is about; empty for a whole file. */
  section: string;
}

/** Which page shows which part of which file. */
function findPlaces(): Place[] {
  const pages = readdirSync(PAGES, {recursive: true, encoding: 'utf8'}).filter((name) => name.endsWith('.md'));
  return pages.flatMap((name) => {
    const page = path.join(PAGES, name);
    return readFileSync(page, 'utf8')
      .split('\n')
      .flatMap((line) => {
        const [, kind, file, section = '', lead] = DIRECTIVE.exec(line) ?? [];
        if (!kind || kind === 'generate' || !existsSync(path.join(REPO, file))) return [];
        const lines = select(file, section, Boolean(lead));
        return [{page, file, section, shown: new Set(lines.map(({slug}) => slug).filter(Boolean))}];
      });
  });
}

/** `file` is where the line was written, which is what its links are relative to. */
function relink(line: Line, file: string, page: string, places: Place[]): string {
  if (line.fenced) return line.text;
  return line.text.replace(LINK, (whole, label: string, target: string, hash = '') => {
    if (/^[a-z][a-z0-9+.-]*:/i.test(target)) return whole;
    const wanted = target ? path.posix.join(path.posix.dirname(file), target) : file;
    // A picture of the site, shown by a document that GitHub shows too.
    if (wanted.startsWith(STATIC)) return `${label}(/${wanted.slice(STATIC.length)})`;
    // One page's link to another is right as it is.
    if (path.join(REPO, file) === page && path.join(REPO, wanted).startsWith(PAGES)) return whole;
    const anchor = hash.slice(1);
    const candidates = places.filter((place) => place.file === wanted);
    const found = anchor
      ? candidates.find(({section, shown}) => section === anchor || shown.has(anchor))
      : (candidates.find(({section}) => !section) ?? candidates[0]);
    if (!found) return `${label}(${siteConfig.githubRepo}/blob/main/${wanted}${hash})`;
    const to = path.relative(path.dirname(page), found.page);
    return `${label}(${to.startsWith('.') ? to : `./${to}`}${found.shown.has(anchor) ? hash : ''})`;
  });
}

function expand(line: Line, page: string, places: Place[]): string {
  const [, kind, name, section, lead] = DIRECTIVE.exec(line.text) ?? [];
  if (!kind) {
    if (/^<!-- (include|generate)/.test(line.text)) throw new Error(`${page}: cannot read ${line.text}`);
    return relink(line, path.relative(REPO, page), page, places);
  }
  if (kind === 'generate') {
    if (!Object.hasOwn(generators, name)) throw new Error(`${page}: nothing generates "${name}"`);
    return generators[name](REPO);
  }
  let lines: Line[];
  if (kind === 'include-if-present') {
    if (!existsSync(path.join(REPO, name))) return '';
    lines = shift(parse(readFileSync(path.join(REPO, name), 'utf8')), 1);
  } else {
    lines = select(name, section, Boolean(lead));
  }
  return lines.map((each) => relink(each, name, page, places)).join('\n');
}

export function repoContent({filePath, fileContent}: {filePath: string; fileContent: string}): string {
  if (!filePath.startsWith(PAGES)) return fileContent;
  const places = findPlaces();
  return parse(fileContent)
    .map((line) => expand(line, filePath, places))
    .join('\n');
}
