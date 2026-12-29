/** One function per endpoint. */
import { http } from './client';
import { areaText } from '#lib/photoArea.js';
import type * as T from './types';

const get = async <R>(url: string, params?: object) => (await http.get<R>(url, { params })).data;
const post = async <R>(url: string, body?: unknown) => (await http.post<R>(url, body)).data;
const put = async <R>(url: string, body: unknown) => (await http.put<R>(url, body)).data;
const id = encodeURIComponent;

/** The address of a finished photo or its source: whole at the size of a screen, or a part at full size. */
export const jobPicture = (jobId: string, of: 'result' | 'source', area: T.Area | null) =>
  `/api/jobs/${id(jobId)}/picture?of=${of}${area ? `&area=${areaText(area)}` : ''}`;

/** Where the browser saves a finished file from, and all of a batch. */
export const jobFile = (jobId: string) => `/api/jobs/${id(jobId)}/file`;
export const batchArchive = (batchId: string) => `/api/batches/${id(batchId)}/archive`;

export const api = {
  session: () => get<T.Session>('/session'),
  signIn: (passphrase: string) => post<void>('/session', { passphrase }),
  signOut: () => http.delete<void>('/session'),
  options: () => get<T.Options>('/options'),
  system: () => get<T.System>('/system'),
  switchGpu: (index: number, enabled: boolean) => put<T.Gpu>(`/system/gpus/${index}`, { enabled }),
  smoke: () => get<T.Task>('/system/smoke'),
  startSmoke: () => post<T.Task>('/system/smoke'),
  engines: () => get<T.Engine[]>('/engines'),
  downloadSuggested: () => post<T.Engine[]>('/engines/download'),
  downloadEngine: (engineId: string) => post<T.Engine>(`/engines/${id(engineId)}/download`),
  verifyEngine: (engineId: string) => post<T.Engine>(`/engines/${id(engineId)}/verify`),
  removeEngine: async (engineId: string) =>
    (await http.delete<T.Engine>(`/engines/${id(engineId)}/weights`)).data,
  roots: () => get<string[]>('/media/roots'),
  browse: (root: string, path: string, cursor: string | null) =>
    get<T.Page<T.MediaEntry>>('/media/browse', { root, path, cursor, limit: 100 }),
  search: (filters: object, cursor: string | null) =>
    get<T.Page<T.MediaHit>>('/media/search', { ...filters, cursor, limit: 60 }),
  mediaIndex: () => get<T.Task>('/media/index'),
  startMediaIndex: () => post<T.Task>('/media/index'),
  mediaInfo: (root: string, path: string) => get<T.MediaInfo>('/media/info', { root, path }),
  mediaScan: (root: string, path: string) => get<T.MediaScan>('/media/scan', { root, path }),
  startMediaScan: (root: string, path: string) => post<T.MediaScan>('/media/scan', { root, path }),
  createRound: (body: T.RoundRequest) => post<T.Round>('/rounds', body),
  createPhotoRound: (body: T.PhotoRoundRequest) => post<T.Round>('/photos/rounds', body),
  rounds: (cursor: string | null, filters?: object) =>
    get<T.Page<T.RoundSummary>>('/rounds', { ...filters, cursor, limit: 25 }),
  round: (roundId: string) => get<T.Round>(`/rounds/${id(roundId)}`),
  cancelRound: (roundId: string) => post<T.Round>(`/rounds/${id(roundId)}/cancel`),
  retryOriginals: (roundId: string) => post<T.Round>(`/rounds/${id(roundId)}/originals`),
  saveScores: (roundId: string, body: T.Scores) =>
    put<T.Round>(`/rounds/${id(roundId)}/scores`, body),
  results: () => get<T.Result[]>('/results'),
  agreement: () => get<T.Agreement[]>('/results/agreement'),
  createPreview: (body: T.PreviewRequest) => post<T.Preview>('/previews', body),
  previewJob: (jobId: string) => post<T.Preview>(`/jobs/${id(jobId)}/preview`, {}),
  preview: (previewId: string) => get<T.Preview>(`/previews/${id(previewId)}`),
  cancelPreview: (previewId: string) => post<T.Preview>(`/previews/${id(previewId)}/cancel`),
  queuePreview: (previewId: string, outputId: string) =>
    post<T.QueuedBatch>(`/previews/${id(previewId)}/outputs/${id(outputId)}/queue`, {}),
  photoOptions: () => get<T.PhotoOptions>('/photos/options'),
  browsePhotos: (root: string, path: string, cursor: string | null) =>
    get<T.PhotoFolder>('/photos/browse', { root, path, cursor, limit: 100 }),
  photoInfo: (root: string, path: string) => get<T.PhotoInfo>('/photos/info', { root, path }),
  planPhotos: (body: T.PhotoJobsRequest) => post<T.PhotoPlan>('/photos/plan', body),
  queuePhotos: (body: T.PhotoJobsRequest) => post<T.QueuedPhotos>('/photos/jobs', body),
  previewPhoto: (body: T.PhotoPreviewRequest) => post<T.Preview>('/photos/previews', body),
  photoPresets: () => get<T.PhotoPreset[]>('/photos/presets'),
  createPhotoPreset: (body: T.PhotoPresetRequest) => post<T.PhotoPreset>('/photos/presets', body),
  deletePhotoPreset: (presetId: string) => http.delete<void>(`/photos/presets/${id(presetId)}`),
  presets: () => get<T.Preset[]>('/presets'),
  presetSummary: (presetId: string, body: T.Overrides) =>
    post<T.PresetSummary>(`/presets/${id(presetId)}/summary`, body),
  createPreset: (body: T.PresetRequest) => post<T.Preset>('/presets', body),
  updatePreset: (presetId: string, body: T.PresetRequest) =>
    put<T.Preset>(`/presets/${id(presetId)}`, body),
  deletePreset: (presetId: string) => http.delete<void>(`/presets/${id(presetId)}`),
  profiles: () => get<T.Profile[]>('/profiles'),
  setProfile: (kind: T.Profile['source_kind'], body: T.ProfileRequest) =>
    put<T.Profile>(`/profiles/${id(kind)}`, body),
  createJobs: (body: T.JobRequest) => post<T.QueuedBatch>('/jobs', body),
  planJobs: (body: T.JobRequest) => post<T.QueuePlan>('/jobs/plan', body),
  jobs: (cursor: string | null, filters?: object) =>
    get<T.Page<T.JobSummary>>('/jobs', { ...filters, cursor, limit: 25 }),
  job: (jobId: string) => get<T.Job>(`/jobs/${id(jobId)}`),
  cancelJob: (jobId: string) => post<T.Job>(`/jobs/${id(jobId)}/cancel`),
  retryJob: (jobId: string) => post<T.Job>(`/jobs/${id(jobId)}/retry`),
  moveJobToTop: (jobId: string) => post<T.Job>(`/jobs/${id(jobId)}/move`, { to: 'top' }),
  preferences: () => get<T.Preferences>('/preferences'),
  savePreferences: (body: T.Preferences) => put<T.Preferences>('/preferences', body),
  queue: () => get<T.Queue>('/queue'),
  pauseQueue: (paused: boolean) => put<T.Queue>('/queue', { paused }),
  /** The newest of all, finished ones too. */
  batches: () => get<T.Page<T.Batch>>('/batches', { limit: 100 }),
  activeBatches: () => get<T.Page<T.Batch>>('/batches', { active: true, limit: 100 }),
  cancelBatch: (batchId: string) => post<T.Batch>(`/batches/${id(batchId)}/cancel`),
  /** Its first byte: refused with the reason when the file cannot be had. */
  tryJobFile: (jobId: string) =>
    http.get<string>(`/jobs/${id(jobId)}/file`, { headers: { Range: 'bytes=0-0' } }),
  batchFiles: (batchId: string) => get<T.BatchFiles>(`/batches/${id(batchId)}/files`),
  uploadLimits: () => get<T.UploadLimits>('/uploads/limits'),
  uploads: (media: T.Media | null, cursor: string | null) =>
    get<T.Page<T.UploadSet>>('/uploads', { media, cursor, limit: 100 }),
  upload: (setId: string) => get<T.UploadSet>(`/uploads/${id(setId)}`),
  uploadFiles: (setId: string, params: object) =>
    get<T.Page<T.UploadFile>>(`/uploads/${id(setId)}/files`, params),
  createUpload: (body: T.UploadRequest) => post<T.UploadSet>('/uploads', body),
  deleteUpload: (setId: string, results: boolean) =>
    http.delete<void>(`/uploads/${id(setId)}`, { params: { results } }),
};
