/**
 * Names for the contract's types. `schema.d.ts` is generated from backend/openapi.json: run
 * `npm run types` after the contract changes, and never edit it by hand.
 */
import type { components } from './schema';

type Schemas = components['schemas'];

/** The API always sends every field; the contract calls those with a default optional. */
type Sent<T> = T extends (infer Item)[]
  ? Sent<Item>[]
  : T extends object
    ? { [Key in keyof T]-?: Sent<Exclude<T[Key], undefined>> }
    : T;

export type Page<T> = Omit<Sent<Schemas['Page_JobSummary_']>, 'items'> & { items: T[] };

export type Session = Sent<Schemas['Session']>;
export type System = Sent<Schemas['System']>;
export type Gpu = System['gpus'][number];
export type Task = Sent<Schemas['Task']>;
export type Options = Sent<Schemas['Options']>;
export type Choice<V> = Omit<Sent<Schemas['MotionChoice']>, 'value'> & { value: V };
export type OutputSettings = Sent<Schemas['OutputSettings']>;
export type Engine = Sent<Schemas['Engine']>;
export type MediaEntry = Sent<Schemas['MediaEntry']>;
export type MediaHit = Sent<Schemas['MediaHit']>;
export type MediaInfo = Sent<Schemas['MediaInfo']>;
export type MediaScan = Sent<Schemas['MediaScan']>;
export type Suggestion = Sent<Schemas['Suggestion']>;
export type Grade = Sent<Schemas['Grade']>;
export type Output = Sent<Schemas['Output']>;
export type Clip = Sent<Schemas['Clip']>;
export type RoundSummary = Sent<Schemas['RoundSummary']>;
export type Round = Sent<Schemas['Round']>;
export type Result = Sent<Schemas['Result']>;
export type Agreement = Sent<Schemas['Agreement']>;
export type ModelState = Engine['state'];

export type Preview = Sent<Schemas['Preview']>;
export type PreviewOutput = Preview['outputs'][number];
export type PreviewRequest = Schemas['PreviewRequest'];
export type PreviewSetting = PreviewRequest['settings'][number];
export type Preset = Sent<Schemas['Preset']>;
export type Profile = Sent<Schemas['Profile']>;
export type Job = Sent<Schemas['Job']>;
export type JobSummary = Sent<Schemas['JobSummary']>;
export type JobProgress = NonNullable<JobSummary['progress']>;
export type Batch = Sent<Schemas['Batch']>;
export type Preferences = Sent<Schemas['Preferences']>;
export type Queue = Sent<Schemas['Queue']>;
export type QueuedBatch = Sent<Schemas['QueuedBatch']>;
export type QueuePlan = Sent<Schemas['QueuePlan']>;

export type ClipRequest = Schemas['ClipRequest'];
export type RoundRequest = Schemas['RoundRequest'];
export type Scores = Schemas['Scores'];
export type PhotoOptions = Sent<Schemas['PhotoOptions']>;
export type PhotoFolder = Sent<Schemas['PhotoFolder']>;
export type PhotoInfo = Sent<Schemas['PhotoInfo']>;
export type PhotoPlan = Sent<Schemas['PhotoPlan']>;
export type QueuedPhotos = Sent<Schemas['QueuedPhotos']>;
export type PhotoPreset = Sent<Schemas['PhotoPreset']>;
export type PhotoSettings = Sent<Schemas['PhotoSettings']>;
/** What to make of a photo; every field is said. */
export type PhotoRecipe = Sent<Schemas['PhotoRecipe']>;
export type PhotoPresetRequest = Schemas['PhotoPresetRequest'];
export type PhotoJobsRequest = Schemas['PhotoJobsRequest'];
export type PhotoPreviewRequest = Schemas['PhotoPreviewRequest'];
export type PhotoRoundRequest = Schemas['PhotoRoundRequest'];
export type PhotoClipRequest = Schemas['PhotoClipRequest'];
export type ProfileRequest = Schemas['ProfileRequest'];
export type PresetRequest = Schemas['PresetRequest'];
export type PresetSummary = Sent<Schemas['PresetSummary']>;
export type Overrides = Schemas['Overrides'];
export type JobRequest = Schemas['JobRequest'];

export type UploadLimits = Sent<Schemas['UploadLimits']>;
export type UploadSet = Sent<Schemas['UploadSet']>;
export type UploadFile = Sent<Schemas['UploadFile']>;
export type UploadRequest = Schemas['UploadRequest'];
export type BatchFiles = Sent<Schemas['BatchFiles']>;

export type Media = JobSummary['media'];
export type CleanupStep = Suggestion['cleanup'][number];
export type Area = PhotoClipRequest['area'];
export type PhotoScale = PhotoRoundRequest['scale'];
export type SourceKind = RoundRequest['source_kind'];
export type PhotoKind = PhotoRoundRequest['source_kind'];
/** Of a video or a photo. */
export type AnyKind = Round['source_kind'];
export type Motion = NonNullable<Round['motion']>;
export type OnExisting = JobRequest['on_existing'];
export type Height = NonNullable<Round['height']>;
export type GradeFlag = Grade['flags'][number];
export type GradeMetric = Grade['parts'][number]['name'];
export type GradeState = Grade['parts'][number]['state'];
