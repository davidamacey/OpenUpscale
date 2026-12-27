import type { Engine, Options, Queue, System } from './api/types';

/** Text to paste into a question or a report: no folder, address, file name or secret. */
export function diagnosis(
  system: System,
  options: Options,
  engines: Engine[],
  queue: Queue
): string {
  const codecs = options.codecs.map(
    (codec) =>
      `${codec.label} ${codec.supported ? codec.bit_depths.map((bits) => `${bits}-bit`).join(' and ') : 'no'}`
  );
  const names = (installed: boolean) =>
    engines
      .filter((engine) => engine.installed === installed)
      .map((engine) => engine.id)
      .join(', ') || 'none';
  return [
    `OpenUpscale ${system.version}`,
    `Worker: ${system.worker_online ? 'online' : 'offline'}`,
    ...system.gpus.map(
      (gpu) =>
        `Card ${gpu.index}: ${gpu.name}, ${gpu.memory_used_mb} of ${gpu.memory_total_mb} MB in use` +
        (gpu.encodes.length ? `, encodes ${gpu.encodes.join(' and ')}` : '') +
        (gpu.online ? (gpu.hold ? `, ${gpu.hold}` : '') : ', not running')
    ),
    `Encoders: ${codecs.join(', ')}`,
    `Models ready: ${names(true)}`,
    `Models missing: ${names(false)}`,
    ...system.folders.map(
      (folder) =>
        `Folder ${folder.name}: ${folder.empty ? 'empty, ' : ''}${folder.free_gb} GB free, ` +
        (folder.writable ? 'read and write' : 'read only')
    ),
    `Queue: ${queue.waiting} waiting${queue.hold ? `, ${queue.hold}` : ''}`,
    `Plex: ${system.plex}`,
    `AI grade: ${system.grading.status}, faces ${system.grading.faces}`,
  ].join('\n');
}
