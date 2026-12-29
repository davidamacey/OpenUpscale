/** Lucide icons (ISC), one deep import each so the bundle holds only these. */
import type { LucideIcon } from '@lucide/svelte';
import Check from '@lucide/svelte/icons/check';
import Columns2 from '@lucide/svelte/icons/columns-2';
import Cpu from '@lucide/svelte/icons/cpu';
import Download from '@lucide/svelte/icons/download';
import Film from '@lucide/svelte/icons/film';
import Folder from '@lucide/svelte/icons/folder';
import Image from '@lucide/svelte/icons/image';
import LayoutGrid from '@lucide/svelte/icons/layout-grid';
import List from '@lucide/svelte/icons/list';
import LoaderCircle from '@lucide/svelte/icons/loader-circle';
import MoveHorizontal from '@lucide/svelte/icons/move-horizontal';
import Pause from '@lucide/svelte/icons/pause';
import Play from '@lucide/svelte/icons/play';
import Plus from '@lucide/svelte/icons/plus';
import RefreshCw from '@lucide/svelte/icons/refresh-cw';
import Repeat from '@lucide/svelte/icons/repeat';
import Search from '@lucide/svelte/icons/search';
import Settings from '@lucide/svelte/icons/settings';
import SkipBack from '@lucide/svelte/icons/skip-back';
import SkipForward from '@lucide/svelte/icons/skip-forward';
import Square from '@lucide/svelte/icons/square';
import SquareDashed from '@lucide/svelte/icons/square-dashed';
import SquareSplitHorizontal from '@lucide/svelte/icons/square-split-horizontal';
import Trash2 from '@lucide/svelte/icons/trash-2';
import TriangleAlert from '@lucide/svelte/icons/triangle-alert';
import Upload from '@lucide/svelte/icons/upload';
import Volume2 from '@lucide/svelte/icons/volume-2';
import X from '@lucide/svelte/icons/x';
import ZoomIn from '@lucide/svelte/icons/zoom-in';
import ZoomOut from '@lucide/svelte/icons/zoom-out';

export const ICONS = {
  upload: Upload,
  check: Check,
  'columns-2': Columns2,
  cpu: Cpu,
  download: Download,
  film: Film,
  folder: Folder,
  image: Image,
  'layout-grid': LayoutGrid,
  list: List,
  'loader-circle': LoaderCircle,
  'move-horizontal': MoveHorizontal,
  pause: Pause,
  play: Play,
  plus: Plus,
  'refresh-cw': RefreshCw,
  repeat: Repeat,
  search: Search,
  settings: Settings,
  'skip-back': SkipBack,
  'skip-forward': SkipForward,
  square: Square,
  'square-dashed': SquareDashed,
  'square-split-horizontal': SquareSplitHorizontal,
  'trash-2': Trash2,
  'triangle-alert': TriangleAlert,
  'volume-2': Volume2,
  x: X,
  'zoom-in': ZoomIn,
  'zoom-out': ZoomOut,
} satisfies Record<string, LucideIcon>;

export type IconName = keyof typeof ICONS;
