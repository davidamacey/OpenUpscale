/** Mirrors backend/app/schemas.py, name for name. Change the two together. */

export type SourceKind =
  'live-action' | 'film' | 'interlaced' | 'black-and-white' | 'animation' | 'home-video';
export type Motion = 'auto' | 'progressive' | 'ivtc' | 'match' | 'bob';
export type Height = 480 | 720 | 1080 | 2160;
export type TaskStatus = 'idle' | 'queued' | 'running' | 'done' | 'failed';
export type RoundStatus = 'rendering' | 'ready' | 'scored' | 'failed' | 'cancelled';
export type JobStatus = 'queued' | 'running' | 'done' | 'failed' | 'cancelled';
export type GradeStatus = 'off' | 'queued' | 'running' | 'done' | 'failed';
export type GradeFlag = 'halo' | 'drift' | 'invented' | 'face' | 'lettering' | 'flicker';
export type GradeMetric =
  | 'blockiness'
  | 'sharpness'
  | 'arniqa'
  | 'uvq'
  | 'halo'
  | 'source_match'
  | 'embedding_match'
  | 'faces'
  | 'lettering'
  | 'flicker';
export type GradeState = 'better' | 'same' | 'worse' | 'not-applicable' | 'error';

export interface Page<T> {
  items: T[];
  next_cursor: string | null;
}

export interface Session {
  mode: 'open' | 'passphrase' | 'gate';
  signed_in: boolean;
  sign_out_url: string | null;
}

export interface Gpu {
  index: number;
  name: string;
  memory_used_mb: number;
  memory_total_mb: number;
}

export interface Folder {
  name: string;
  path: string;
  writable: boolean;
  free_gb: number;
}

interface Grading {
  status: 'off' | 'not-installed' | 'ready';
  faces: 'off' | 'not-installed' | 'ready';
}

export interface System {
  gpus: Gpu[];
  folders: Folder[];
  worker_online: boolean;
  plex: 'off' | 'connected' | 'error';
  grading: Grading;
}

export interface Task {
  status: TaskStatus;
  log: string;
}

export interface Engine {
  id: string;
  name: string;
  description: string;
  licence: string;
  installed: boolean;
}

export interface MediaEntry {
  name: string;
  path: string;
  is_dir: boolean;
  size_bytes: number;
  thumb_url: string | null;
  title: string | null;
  subtitle: string | null;
  summary: string | null;
  /** Upright picture (2:3) instead of 16:9. */
  poster: boolean;
}

export interface MediaInfo {
  width: number;
  height: number;
  sample_aspect_ratio: string;
  duration_s: number;
  video_codec: string;
  frame_rate: string;
  audio_codecs: string[];
}

export interface ClipRequest {
  root: string;
  path: string;
  start_s: number;
  seconds: number;
}

export interface RoundRequest {
  name: string;
  source_kind: SourceKind;
  held_out: boolean;
  height: Height;
  motion: Motion;
  clips: ClipRequest[];
  engines: string[];
}

interface GradePart {
  name: GradeMetric;
  value: number | null;
  /** The same for a plain resize. */
  baseline: number | null;
  state: GradeState;
}

export interface Grade {
  /** 0 to 100, 50 is a plain resize; null if one part failed. */
  score: number | null;
  version: string;
  flags: GradeFlag[];
  parts: GradePart[];
}

export interface Output {
  id: string;
  label: string;
  status: JobStatus;
  video_url: string | null;
  engine: string | null;
  rank: number | null;
  severe: boolean | null;
  note: string | null;
  grade: Grade | null;
}

export interface Clip {
  id: string;
  source: string;
  start_s: number;
  seconds: number;
  outputs: Output[];
}

export interface RoundSummary {
  id: string;
  name: string;
  source_kind: SourceKind;
  held_out: boolean;
  status: RoundStatus;
  created_at: string;
}

export interface Round extends RoundSummary {
  height: Height;
  motion: Motion;
  clips: Clip[];
  /** Why a failed round failed; names no engine or label. */
  error: string | null;
  /** Null until the round is scored. */
  grade_status: GradeStatus | null;
}

export interface Score {
  output_id: string;
  rank: number;
  severe: boolean;
  note: string;
}

export interface Scores {
  scores: Score[];
}

export interface Result {
  source_kind: SourceKind;
  engine: string;
  clips: number;
  wins: number;
  held_out_clips: number;
  held_out_wins: number;
  severe: number;
  passes: boolean;
  graded_clips: number;
  median_grade: number | null;
  flagged_clips: number;
}

export interface Agreement {
  /** Null: every kind together. */
  source_kind: SourceKind | null;
  pairs: number;
  clips: number;
  titles: number;
  /** 0 to 1; 0.5 is guessing. */
  agreement: number | null;
  low: number | null;
  high: number | null;
  severe: number;
  severe_flagged: number;
  wrongly_flagged: number;
  trusted: boolean;
}

export interface ProfileRequest {
  engine: string;
  round_id: string | null;
}

export interface Profile extends ProfileRequest {
  source_kind: SourceKind;
}

export interface JobRequest {
  root: string;
  path: string;
  engine: string;
  height: Height;
  motion: Motion;
}

export interface Job {
  id: string;
  source: string;
  engine: string;
  height: Height;
  motion: Motion;
  status: JobStatus;
  output: string | null;
  log: string;
  created_at: string;
}

export interface QueuedJobs {
  jobs: Job[];
  /** Videos left out because their name is not valid UTF-8. */
  skipped: number;
}
