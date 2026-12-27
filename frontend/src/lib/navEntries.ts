import type { RouteId } from '$app/types';
import type { IconName } from './components/ui/iconRegistry';

interface NavGroup {
  label: string;
  items: {
    href: Exclude<RouteId, '/judge/[id]' | '/previews/[id]'>;
    label: string;
    icon: IconName;
  }[];
}

export const NAV: NavGroup[] = [
  {
    label: 'Compare',
    items: [
      { href: '/videos', label: 'Videos', icon: 'film' },
      { href: '/judge', label: 'Judge', icon: 'columns-2' },
    ],
  },
  { label: 'Upscale', items: [{ href: '/queue', label: 'Queue', icon: 'list' }] },
  {
    label: 'System',
    items: [
      { href: '/models', label: 'Models', icon: 'cpu' },
      { href: '/settings', label: 'Settings', icon: 'settings' },
    ],
  },
];
