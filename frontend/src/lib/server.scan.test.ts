/** What the web server and the build must say to a browser: nginx.conf and the policy in the page. */
import { readFileSync } from 'node:fs';
import { expect, it } from 'vitest';

const read = (path: string) =>
  readFileSync(new URL(`../../${path}`, import.meta.url), 'utf-8').replace(/^\s*#.*$/gm, '');
const nginx = read('nginx/nginx.conf');

it('sends the security headers with every answer, errors and cached files included', () => {
  const everywhere = nginx.slice(nginx.indexOf('server {'), nginx.indexOf('location'));
  // Without this a location with a header of its own drops all the others.
  expect(everywhere).toContain('add_header_inherit merge;');
  expect(everywhere).toContain('add_header X-Content-Type-Options "nosniff" always;');
  expect(everywhere).toContain(
    `add_header Content-Security-Policy "frame-ancestors 'self'" always;`
  );
  expect(nginx).not.toContain('add_header_inherit off');
});

it('compresses text files', () => {
  expect(nginx).toContain('gzip on;');
  const types = /gzip_types ([^;]+);/.exec(nginx)?.[1].split(/\s+/);
  expect(types).toEqual(expect.arrayContaining(['application/javascript', 'text/css']));
});

it('lets the page run its own scripts only', () => {
  expect(read('vite.config.ts')).toMatch(/csp: \{\s+mode: 'hash',[^}]+'script-src': \['self'\]/);
});
