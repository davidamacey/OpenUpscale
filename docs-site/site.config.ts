/** Every project-specific value of the docs site; docusaurus.config.ts reads them from here. */

const githubRepo = 'https://github.com/davidamacey/OpenUpscale';

export const siteConfig = {
  title: 'OpenUpscale',
  tagline: 'Make old video and photos sharper and bigger, on your own NVIDIA graphics card',
  favicon: 'img/favicon.svg',

  // GitHub Pages deployment target.
  organizationName: new URL(githubRepo).pathname.split('/')[1],
  projectName: 'OpenUpscale',
  url: 'https://davidamacey.github.io',
  baseUrl: '/OpenUpscale/',

  githubRepo,
  editUrlBase: `${githubRepo}/tree/main/docs-site/`,

  license: 'AGPL-3.0',
  copyrightHolder: 'OpenUpscale contributors',
};
