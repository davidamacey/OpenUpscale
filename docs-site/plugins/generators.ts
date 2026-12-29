/** Pages made from the files that the program itself reads. Each takes the repository's folder and gives Markdown. */
import {readFileSync} from 'node:fs';
import path from 'node:path';

const read = (repo: string, file: string) => readFileSync(path.join(repo, file), 'utf8');

/** Text of a data file, as text of a page: `<GATE_DOMAIN>` is not a tag, and `|` ends no cell. */
const plain = (text: string) =>
  text.replaceAll('<', '&lt;').replaceAll('|', '\\|').replaceAll('*', '\\*').replaceAll('_', '\\_');

/** The rows of a tab-separated file whose first line names the columns, after a `#`. */
function table(repo: string, file: string): Record<string, string>[] {
  const [head, ...rows] = read(repo, file).trimEnd().split('\n');
  const names = head.replace(/^#\s*/, '').split('\t');
  return rows
    .filter((row) => row && !row.startsWith('#'))
    .map((row) => Object.fromEntries(row.split('\t').map((value, i) => [names[i], value])));
}

function size(bytes: number): string {
  return bytes >= 1e9 ? `${(bytes / 1e9).toFixed(1)} GB` : `${Math.max(1, Math.round(bytes / 1e6))} MB`;
}

function models(repo: string): string {
  const weights = new Map(table(repo, 'models/manifest.tsv').map((row) => [row.name, Number(row.bytes)]));
  return table(repo, 'models/engines.tsv')
    .map((model) => {
      const files = model.weights ? model.weights.split(',') : [];
      const bytes = files.reduce((sum, name) => sum + (weights.get(name) ?? NaN), 0);
      if (Number.isNaN(bytes)) throw new Error(`models/manifest.tsv lacks a file of ${model.id}`);
      const facts = [
        ['Good for', plain(model.good_for)],
        ['Weak at', plain(model.weak_at)],
        ['Media', {video: 'videos', photo: 'photos', 'video,photo': 'videos and photos'}[model.media]],
        ['Offered for', model.kinds.split(',').join(', ')],
        ['Work', {light: 'light', medium: 'medium', heavy: 'heavy', extreme: 'very slow'}[model.cost]],
        ['Enlarges', Number(model.scale) > 1 ? `${model.scale}x, then resized to the asked size` : ''],
        ['Source', Number(model.min_lines) ? `from ${model.min_lines} lines` : ''],
        ['Graphics memory', Number(model.needs_gb) ? `${model.needs_gb} GB free` : ''],
        ['Download', bytes ? size(bytes) : 'none'],
        ['Licence', plain(model.licence) + (model.licence_page ? ` [Terms](${model.licence_page})` : '')],
        ['Credit', plain(model.credit)],
        ['More', `[Project page](${model.page})`],
      ];
      const rows = facts.filter(([, value]) => value).map(([name, value]) => `- **${name}:** ${value}`);
      return [`## ${model.name} (\`${model.id}\`)`, '', ...rows, ''].join('\n');
    })
    .join('\n');
}

function weights(repo: string): string {
  const rows = table(repo, 'models/manifest.tsv').map(
    ({name, group, file, licence, bytes}) =>
      `| \`${name}\` | \`${group}\` | \`${file}\` | ${size(Number(bytes))} | ${licence} |`,
  );
  return ['| Name | Group | File | Size | Licence |', '| --- | --- | --- | --- | --- |', ...rows].join('\n');
}

/** `.env.example`: a comment explains the settings right below it. */
function settings(repo: string): string {
  const out: string[] = [];
  let comment: string[] = [];
  let names: string[] = [];
  const flush = () => {
    // A list, since some defaults and addresses are too long for a table.
    if (names.length) out.push(`- ${names.join(', ')}<br/>${plain(comment.join(' '))}`);
    comment = [];
    names = [];
  };
  let started = false;
  for (const line of read(repo, '.env.example').split('\n')) {
    const section = /^# --- (.+?) -+$/.exec(line)?.[1];
    const [, name, value] = /^([A-Z][A-Z0-9_]*)=(.*)$/.exec(line) ?? [];
    if (section) {
      flush();
      started = true;
      out.push('', `## ${section}`, '');
    } else if (name) {
      if (!started) throw new Error('.env.example: a setting before the first section');
      names.push(`\`${name}=${value}\``);
    } else if (started) {
      if (names.length || !line) flush();
      if (line) comment.push(line.replace(/^#\s?/, ''));
    }
  }
  flush();
  return out.join('\n');
}

interface Operation {
  summary?: string;
  description?: string;
  tags?: string[];
}

function routes(repo: string): string {
  const {paths} = JSON.parse(read(repo, 'backend/openapi.json')) as {
    paths: Record<string, Record<string, Operation>>;
  };
  const groups = new Map<string, string[]>();
  for (const [route, methods] of Object.entries(paths)) {
    for (const [method, {summary = '', description, tags = ['other']}] of Object.entries(methods)) {
      const what = plain((description ?? summary).replaceAll('\n', ' '));
      const rows = groups.get(tags[0]) ?? [];
      rows.push(`| \`${method.toUpperCase()} ${route}\` | ${what} |`);
      groups.set(tags[0], rows);
    }
  }
  return [...groups]
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([tag, rows]) => [`## ${tag}`, '', '| Route | What |', '| --- | --- |', ...rows, ''].join('\n'))
    .join('\n');
}

/** What `./openupscale.sh help` prints. */
function help(repo: string): string {
  const text = /usage\(\) \{\n\s*cat << 'EOF'\n([\s\S]*?)\nEOF\n/.exec(read(repo, 'scripts/help.sh'))?.[1];
  if (!text) throw new Error('scripts/help.sh: no text in usage()');
  return ['```text', text, '```'].join('\n');
}

export const generators: Record<string, (repo: string) => string> = {models, weights, settings, routes, help};
