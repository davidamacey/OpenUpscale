import type {SidebarsConfig} from '@docusaurus/plugin-content-docs';

const category = (label: string, items: string[]) => ({type: 'category' as const, label, items});

const sidebars: SidebarsConfig = {
  docsSidebar: [
    'intro',
    category('Getting started', [
      'getting-started/requirements',
      'getting-started/install',
      'getting-started/first-upscale',
    ]),
    'photos',
    category('Command line', ['command-line/upscaling', 'command-line/options', 'command-line/compare']),
    category('Web app', [
      'web-app/overview',
      'web-app/uploads',
      'web-app/finding-videos',
      'web-app/settings-for-a-video',
      'web-app/previews',
      'web-app/queue',
      'web-app/judging',
      'web-app/settings',
      'web-app/access',
      'web-app/plex',
    ]),
    category('Models', ['models/sources', 'models/choosing', 'models/catalogue', 'models/measured', 'models/own-model']),
    category('Quality and encoding', [
      'quality/finished-file',
      'quality/encoding',
      'quality/clean-up',
      'quality/measuring',
      'quality/reproduce',
      'quality/ai-grade',
      'quality/other-tools',
    ]),
    category('How it works', ['how-it-works/architecture', 'how-it-works/pipeline']),
    category('Operations', [
      'operations/troubleshooting',
      'operations/backup',
      'operations/updating-postgres',
      'operations/security',
      'operations/licences',
    ]),
    category('Reference', ['reference/settings', 'reference/api']),
    category('Development', [
      'development/handover',
      'development/contributing',
      'development/testing',
      'development/adding-a-model',
      'development/untested',
      'development/rust-engine',
      'development/release-notes',
      'development/changelog',
    ]),
  ],
};

export default sidebars;
