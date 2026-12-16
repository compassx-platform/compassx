export type VoiceVerb = 'go' | 'open' | 'ask' | 'say' | 'done';

export interface VoiceAction {
  verb: VoiceVerb;
  place: string;
  kind: string;
  id: string;
  title: string;
  path: string;
  text: string;
}

export const PLACE_PATHS: Record<string, string> = {
  home: '/home',
  notebooks: '/notebooks',
  dashboards: '/dashboards',
  catalog: '/data-catalog',
  sql: '/sql-warehouse/editor',
  jobs: '/jobs',
  agents: '/agents',
  runtime: '/agent-runtime',
  monitoring: '/monitoring',
};

const PLACE_ALIASES: Record<string, string> = {
  home: 'home',
  notebook: 'notebooks',
  notebooks: 'notebooks',
  dashboard: 'dashboards',
  dashboards: 'dashboards',
  catalog: 'catalog',
  'data catalog': 'catalog',
  sql: 'sql',
  'sql editor': 'sql',
  warehouse: 'sql',
  'sql warehouse': 'sql',
  job: 'jobs',
  jobs: 'jobs',
  agent: 'agents',
  agents: 'agents',
  nova: 'agents',
  runtime: 'runtime',
  'agent runtime': 'runtime',
  monitoring: 'monitoring',
};

const PREFIXES = [
  'move to the ',
  'move to ',
  'move ',
  'navigate to the ',
  'navigate to ',
  'navigate ',
  'take me to the ',
  'take me to ',
  'go to the ',
  'go to ',
  'go ',
  'open the ',
  'open ',
  'show me the ',
  'show me ',
  'show the ',
  'show ',
];

const FILLERS = new Set([
  'so', 'please', 'thanks', 'thank', 'you', 'the', 'a', 'an', 'to', 'me', 'my',
  'just', 'now', 'ok', 'okay', 'hey', 'hi', 'um', 'uh', 'page',
]);

const GLUE = new Set([
  ...FILLERS,
  'could', 'would', 'can', 'will', 'should', 'i', 'we', 'want', 'like', 'see',
  'switch', 'change', 'head', 'send', 'bring', 'visit', 'take', 'over', 'this',
  'that', 'screen', 'current', 'workspace', 'list', 'view', 'onto', 'into',
  'towards', 'toward', 'us', 'our', 'lets', 'let', 'up', 'around', 'across',
  'back', 'from', 'here', 'open', 'show', 'go', 'move', 'navigate', 'for',
]);

const ALIAS_KEYS = Object.keys(PLACE_ALIASES).sort((left, right) => right.length - left.length);
const QUESTION = /\b(what|how|why|when|who|which|where)\b|\?/i;

export function spokenWords(text: string): string {
  return text.toLowerCase().replace(/[^a-z0-9 ]+/g, ' ').replace(/\s+/g, ' ').trim();
}

function withoutPrefix(words: string): string {
  for (const prefix of PREFIXES) {
    if (words.startsWith(prefix)) return words.slice(prefix.length).trim();
  }
  return words;
}

function withoutFillers(words: string): string {
  return words.split(' ').filter((part) => part && !FILLERS.has(part)).join(' ');
}

function onePlace(words: string): string | null {
  const parts = words.split(' ').filter(Boolean);
  const found: string[] = [];
  for (let index = 0; index < parts.length;) {
    const key = ALIAS_KEYS.find((alias) => parts.slice(index, index + alias.split(' ').length).join(' ') === alias);
    if (key) {
      found.push(PLACE_ALIASES[key]);
      index += key.split(' ').length;
      continue;
    }
    if (!GLUE.has(parts[index])) return null;
    index += 1;
  }
  const places = [...new Set(found)];
  return places.length === 1 ? places[0] : null;
}

export function instantPlace(text: string): string | null {
  if (changesData(text) || QUESTION.test(text)) return null;
  const words = withoutPrefix(spokenWords(text));
  return PLACE_ALIASES[words] ?? PLACE_ALIASES[withoutPrefix(withoutFillers(words))] ?? onePlace(spokenWords(text));
}

export function isQuestion(text: string): boolean {
  return QUESTION.test(text);
}

export function isStopPhrase(text: string): boolean {
  const words = spokenWords(text);
  return words === 'stop' || words === 'cancel' || words === 'never mind' || words === 'nevermind';
}

export function changesData(text: string): boolean {
  return /\b(delete|drop|remove|publish|erase|destroy|overwrite|truncate)\b/i.test(text);
}

export function featurePath(action: VoiceAction): string | null {
  if (action.verb === 'go') return PLACE_PATHS[action.place] ?? null;
  if (action.verb !== 'open') return null;
  if (action.kind === 'dashboard' && action.id) return `/dashboards/${encodeURIComponent(action.id)}`;
  if (action.kind === 'agent' && action.id) return `/agents/${encodeURIComponent(action.id)}`;
  if (action.kind === 'notebook') {
    return action.path ? `/notebooks/open?path=${encodeURIComponent(action.path)}` : '/notebooks';
  }
  if (action.kind === 'table' && action.title) {
    const parts = action.title.split('.');
    if (parts.length < 3) return '/data-catalog';
    const [catalog, schema, ...rest] = parts;
    return `/data-catalog/${encodeURIComponent(catalog)}/${encodeURIComponent(schema)}/table/${encodeURIComponent(rest.join('.'))}`;
  }
  return null;
}

export function actionLabel(action: VoiceAction): string {
  if (action.text) return action.text;
  if (action.verb === 'go') return `Opening ${action.place}`;
  if (action.verb === 'open') return `Opening ${action.title || action.kind}`;
  return action.verb;
}
