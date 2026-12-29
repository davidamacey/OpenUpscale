/** A stand-in for the API, under the app's own HTTP client. An address nobody set up answers 404. */
import { AxiosError, type AxiosResponse } from 'axios';
import { http } from '#lib/api/client.js';
import type {
  Choice,
  Engine,
  Job,
  MediaEntry,
  Options,
  Output,
  OutputSettings,
  Page,
  PhotoInfo,
  PhotoOptions,
  PhotoPlan,
  Preferences,
  Preset,
  Queue,
  Round,
  System,
  Gpu,
  UploadFile,
  UploadLimits,
  UploadSet,
} from '#lib/api/types.js';

interface Request {
  body: unknown;
  params: Record<string, unknown>;
}
type Answer = (request: Request) => unknown;

let answers: Record<string, Answer> = {};
/** Every request that changes something, as `[method and address, body]`. */
export let changes: [string, unknown][] = [];

class Refusal {
  constructor(
    readonly status: number,
    readonly detail: string
  ) {}
}
export const refuse = (status: number, detail: string): never => {
  throw new Refusal(status, detail);
};

/** For example `answer('GET /rounds', () => page([]))`. */
export function answer(address: string, reply: Answer): void {
  answers[address] = reply;
}

export const page = <T>(items: T[], next_cursor: string | null = null): Page<T> => ({
  items,
  next_cursor,
});

export const engine = (id: string, changed: Partial<Engine> = {}): Engine => ({
  id,
  name: `Engine ${id}`,
  scale: 2,
  min_lines: id === 'lanczos' ? 0 : 360,
  cost: 'light',
  needs_gb: 0,
  kinds: ['film'],
  media: ['video'],
  step: 'upscale',
  credit: null,
  good_for: `Good for ${id}`,
  weak_at: `Weak at ${id}`,
  page: `https://example.org/${id}`,
  licence: 'MIT',
  licence_page: `https://example.org/${id}/licence`,
  state: 'ready',
  installed: true,
  size_bytes: 5_000_000,
  bytes_done: 0,
  note: null,
  removable: false,
  ...changed,
});
export const ENGINES: Engine[] = [
  engine('lanczos', { state: 'built-in', size_bytes: 0 }),
  engine('span'),
  engine('vsr', { state: 'missing', installed: false }),
];

const choices = <V extends string | number>(...values: V[]): Choice<V>[] =>
  values.map((value, i) => {
    const words = String(value).replaceAll('-', ' ');
    return {
      value,
      label: words.charAt(0).toUpperCase() + words.slice(1),
      help: '',
      default: i === 0,
      supported: true,
      reason: null,
    };
  });
export const OPTIONS: Options = {
  source_kinds: choices(
    'live-action',
    'film',
    'interlaced',
    'black-and-white',
    'animation',
    'home-video'
  ),
  motions: choices('auto', 'progressive', 'ivtc', 'match', 'bob'),
  aspects: choices('source', '4:3', '16:9'),
  cleanups: choices('deblock', 'denoise', 'dehalo', 'grain').map((c) => ({ ...c, default: false })),
  heights: choices(1080, 480, 720, 2160),
  codecs: [
    { ...choices('hevc')[0], bit_depths: [8, 10] },
    { ...choices('h264')[0], bit_depths: [8] },
    { ...choices('av1')[0], bit_depths: [], supported: false, reason: 'no encoder' },
  ],
  qualities: choices('balanced', 'smaller', 'best'),
  bit_depths: choices(8, 10),
  containers: choices('mkv', 'mp4'),
  audio: choices('copy', 'aac'),
  on_existing: choices('skip', 'keep_both'),
  resolutions: choices('sd', 'hd', 'uhd'),
  round_statuses: choices('rendering', 'ready', 'scored', 'failed', 'cancelled'),
  job_stages: choices('preparing', 'repairing', 'upscaling', 'writing'),
  job_statuses: choices('queued', 'running', 'done', 'failed', 'cancelled'),
};
const inOrder = <C>(list: C[], add: (choice: C, i: number) => object) =>
  list.map((choice, i) => ({ ...choice, ...add(choice, i) }));
export const PHOTO_OPTIONS = {
  kinds: inOrder(choices('photo', 'old-photo', 'drawing'), (_, i) => ({
    engine: ['webphoto', 'webphoto', 'lines'][i],
  })),
  scales: choices(2, 4),
  formats: choices('same', 'jpeg', 'png'),
  cleans: choices('jpeg', 'noise').map((choice) => ({ ...choice, default: false })),
  extensions: ['.jpg', '.png'],
  limits: {
    source_pixels: 200_000_000,
    source_bytes: 1_000_000_000,
    result_pixels: 800_000_000,
    jpeg_side: 65_500,
  },
} as PhotoOptions;
export const PHOTO_ENGINES: Engine[] = [
  engine('webphoto', { media: ['photo'], scale: 4 }),
  engine('lines', { media: ['photo'], scale: 4, size_bytes: 30_000_000 }),
  engine('dejpg', { media: ['photo'], scale: 1, step: 'clean' }),
];

export const WRITTEN: OutputSettings = {
  codec: 'hevc',
  quality: 'balanced',
  bit_depth: 8,
  container: 'mkv',
  audio: 'copy',
};

const preset = (id: string, kind: Preset['source_kind'], uses: string, root?: string): Preset => {
  const name = id.charAt(0).toUpperCase() + id.slice(1);
  return {
    id,
    name,
    built_in: true,
    source_kind: kind,
    engine: kind ? null : uses,
    height: 1080,
    motion: 'auto',
    aspect: 'source',
    cleanup: [],
    output_settings: WRITTEN,
    uses,
    basis: 'suggested',
    basis_label: 'Suggested, not judged yet',
    installed: uses !== 'vsr',
    summary: `Engine ${uses} to 1080p`,
    roots: root ? [root] : [],
  };
};
export const PRESETS: Preset[] = [
  preset('live-action', 'live-action', 'span', 'tv'),
  preset('film', 'film', 'span', 'movies'),
  preset('home-video', 'home-video', 'vsr', 'home'),
  preset('plain-resize', null, 'lanczos'),
];

export function resetServer(): void {
  changes = [];
  answers = {
    'GET /session': () => ({ mode: 'open', signed_in: true, sign_out_url: null }),
    'GET /system': () => SYSTEM,
    'GET /preferences': () => PREFERENCES,
    'GET /options': () => OPTIONS,
    'GET /photos/options': () => PHOTO_OPTIONS,
    'GET /photos/presets': () => [],
    'GET /engines': () => ENGINES,
    'GET /presets': () => PRESETS,
    'GET /profiles': () => [],
    'GET /results': () => [],
    'GET /results/agreement': () => [],
    'GET /rounds': () => page([]),
    'GET /jobs': () => page([]),
    'GET /queue': () => QUEUE,
    'GET /batches': () => page([]),
    'GET /uploads': () => page([]),
    'GET /uploads/limits': () => UPLOAD_LIMITS,
    'GET /media/scan': () => ({ status: 'idle', note: null, suggestion: null }),
  };
}

http.defaults.adapter = async (config) => {
  const address = `${config.method?.toUpperCase()} ${config.url}`;
  const body: unknown = config.data ? JSON.parse(config.data as string) : undefined;
  // A summary is asked with a body, and changes nothing.
  if (config.method !== 'get' && !config.url?.endsWith('/summary')) changes.push([address, body]);
  const base = { headers: {}, statusText: '', config };
  try {
    const reply = answers[address] ?? (() => refuse(404, `nothing answers ${address}`));
    // Copied, as over a network.
    const data = structuredClone(await reply({ body, params: config.params ?? {} })) ?? null;
    return { ...base, status: 200, data };
  } catch (error) {
    if (!(error instanceof Refusal)) throw error;
    const response: AxiosResponse = {
      ...base,
      status: error.status,
      data: { detail: error.detail },
    };
    throw new AxiosError('refused', '', config, null, response);
  }
};

const output = (id: string, label: string): Output => ({
  id,
  label,
  status: 'done',
  video_url: `/api/outputs/${id}/video`,
  picture_url: null,
  engine: null,
  rank: null,
  severe: null,
  same_picture: null,
  note: null,
  grade: null,
});

/** A round of one clip with outputs A and B, ready to be judged. */
export const readyRound = (changed: Partial<Round> = {}): Round => ({
  id: 'r1',
  name: 'Sample Programme',
  media: 'video',
  source_kind: 'film',
  held_out: false,
  status: 'ready',
  created_at: '2026-12-26T10:00:00Z',
  height: 1080,
  motion: 'auto',
  scale: null,
  grade_status: null,
  error: null,
  clips: [
    {
      id: 'c1',
      source: 'tv/a.mkv',
      start_s: 30,
      seconds: 20,
      area: null,
      frame_rate: 25,
      original: { status: 'done', video_url: '/api/clips/c1/original' },
      original_picture_url: null,
      outputs: [output('out-a', 'A'), output('out-b', 'B')],
    },
  ],
  ...changed,
});

export const photo = (name: string, changed: Partial<MediaEntry> = {}): MediaEntry => ({
  name,
  path: name,
  is_dir: false,
  size_bytes: 4e6,
  thumb_url: null,
  title: null,
  subtitle: null,
  summary: null,
  poster: false,
  ...changed,
});
export const PHOTO_INFO: PhotoInfo = {
  width: 4000,
  height: 3000,
  size_bytes: 4e6,
  format: 'JPEG',
  bits: 8,
  colour: 'Display P3',
  alpha: false,
  notes: [],
};
export const photoPlan = (changed: Partial<PhotoPlan> = {}): PhotoPlan => ({
  label: 'pictures',
  new: 1,
  unread: 0,
  time_s: { low: 60, high: 120 },
  size_bytes: { low: 8e6, high: 16e6 },
  already: 0,
  finished: 0,
  skipped: 0,
  too_long: 0,
  refused: 0,
  refusals: [],
  ...changed,
});

export const UPLOAD_LIMITS: UploadLimits = {
  enabled: true,
  reason: null,
  max_total_bytes: 100e9,
  used_bytes: 4e9,
  free_bytes: 96e9,
  max_photo_bytes: 1e9,
  max_files: 5000,
  keep_days: 7,
  part_bytes: 8 * 2 ** 20,
  at_once: 4,
  endpoint: '/api/uploads/files',
  open_to_all: true,
};
export const uploadSet = (changed: Partial<UploadSet> = {}): UploadSet => ({
  id: 'u1',
  media: 'photo',
  name: 'Summer',
  root: 'uploads',
  path: '2026-12-29_0123abcd',
  bytes: 8e6,
  receiving: 0,
  checking: 0,
  ready: 2,
  refused: 0,
  created_at: '2026-12-29T10:00:00Z',
  kept_until: '2027-01-05T10:00:00Z',
  ...changed,
});
export const uploadFile = (name: string, changed: Partial<UploadFile> = {}): UploadFile => ({
  id: `file-${name}`,
  name,
  path: `2026-12-29_0123abcd/${name}`,
  bytes: 5,
  received: 0,
  modified_ms: 1000,
  status: 'receiving',
  note: null,
  url: `/api/uploads/files/${name}`,
  ...changed,
});

/** A round of one area of a photo, ready to be judged. */
export function readyPhotoRound(changed: Partial<Round> = {}): Round {
  const round = readyRound({
    media: 'photo',
    source_kind: 'drawing',
    height: null,
    motion: null,
    scale: 2,
    ...changed,
  });
  round.clips = round.clips.map((clip) => ({
    ...clip,
    source: 'pictures/a.jpg',
    start_s: null,
    seconds: null,
    area: { x: 100, y: 50, w: 1024, h: 768 },
    frame_rate: 0,
    original: { status: 'done', video_url: null },
    original_picture_url: '/api/clips/c1/original/picture',
    outputs: clip.outputs.map((o) => ({
      ...o,
      video_url: null,
      picture_url: `/api/outputs/${o.id}/picture`,
    })),
  }));
  return round;
}

/** The same round after scoring: the server names the engines. */
export function scoredRound(): Round {
  const round = readyRound({ status: 'scored', grade_status: 'off' });
  round.clips[0].outputs.forEach((o, i) =>
    Object.assign(o, { engine: ENGINES[i].id, rank: i + 1, severe: false, note: '' })
  );
  return round;
}

const folder = (name: string, empty: boolean) => ({
  name,
  path: `/media/${name}`,
  writable: false,
  free_gb: 100,
  empty,
});
export const gpu = (index: number, changed: Partial<Gpu> = {}): Gpu => ({
  index,
  uuid: `GPU-${index}`,
  name: 'Test card',
  memory_used_mb: 2000,
  memory_total_mb: 24000,
  online: true,
  enabled: true,
  busy: false,
  hold: null,
  encodes: ['hevc', 'h264'],
  ...changed,
});

export const SYSTEM: System = {
  version: '0.1.0',
  gpus: [gpu(0)],
  folders: [folder('tv', false), folder('movies', true)],
  worker_online: true,
  plex: 'off',
  grading: { status: 'off', faces: 'off' },
};
const PREFERENCES: Preferences = {
  default_preset: null,
  min_free_disk_gb: 10,
  min_free_gpu_mb: 5120,
};

export const QUEUE: Queue = {
  paused: false,
  hold: null,
  waiting: 0,
  waiting_s: null,
  free_disk_gb: 500,
};

export const job = (
  id: string,
  status: Job['status'] = 'done',
  changed: Partial<Job> = {}
): Job => ({
  id,
  media: 'video',
  source: `${id}.mkv`,
  batch: null,
  preset: 'Film',
  engine: 'span',
  height: 1080,
  motion: 'auto',
  aspect: 'source',
  cleanup: [],
  status,
  output_settings: WRITTEN,
  scale: null,
  photo_settings: null,
  pixels: null,
  progress: null,
  note: null,
  card: null,
  runs_on: null,
  waits_for: null,
  output: null,
  output_bytes: null,
  log: '',
  created_at: '2026-12-26T10:00:00Z',
  started_at: null,
  finished_at: null,
  ...changed,
});
