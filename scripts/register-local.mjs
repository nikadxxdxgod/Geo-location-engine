// Register this folder as a local Claude Code plugin (for working on the engine itself).
// Adds the engine folder to env.CLAUDE_CODE_PLUGIN_DIRS in ~/.claude/settings.json, keeping the
// folders already there (e.g. other engines). A copy of the old file is kept as settings.json.bak-<time>.
// Everyone else installs from GitHub instead:  /plugin marketplace add nikadxxdxgod/Geo-location-engine
//
//   node scripts/register-local.mjs          write
//   node scripts/register-local.mjs --dry    only show what would change
//   node scripts/register-local.mjs --remove take the engine folder out again

import { copyFileSync, existsSync, readFileSync, writeFileSync } from 'node:fs';
import { homedir } from 'node:os';
import { delimiter, dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const ENGINE = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const dry = process.argv.includes('--dry');
const remove = process.argv.includes('--remove');
const file = join(homedir(), '.claude', 'settings.json');
const settings = existsSync(file) ? JSON.parse(readFileSync(file, 'utf8')) : {};

settings.env ??= {};
const before = settings.env.CLAUDE_CODE_PLUGIN_DIRS ?? '';
const dirs = before.split(delimiter).map((d) => d.trim()).filter(Boolean);
const same = (d) => d.toLowerCase() === ENGINE.toLowerCase();
const next = remove ? dirs.filter((d) => !same(d)) : dirs.some(same) ? dirs : [...dirs, ENGINE];
const after = next.join(delimiter);

if (after === before) {
  console.log(remove ? 'Not registered — nothing to remove.' : 'Already registered — nothing to change.');
  process.exit(0);
}
if (after) settings.env.CLAUDE_CODE_PLUGIN_DIRS = after;
else delete settings.env.CLAUDE_CODE_PLUGIN_DIRS;

console.log(`${dry ? 'Would change' : 'Changed'} ${file}:`);
console.log(`  CLAUDE_CODE_PLUGIN_DIRS\n    before: ${before || '(empty)'}\n    after:  ${after || '(removed)'}`);
if (dry) process.exit(0);
if (existsSync(file)) {
  const stamp = new Date().toISOString().replace(/[-:]/g, '').replace('T', '-').slice(0, 15);
  copyFileSync(file, `${file}.bak-${stamp}`);
  console.log(`Backup: ${file}.bak-${stamp}`);
}
writeFileSync(file, JSON.stringify(settings, null, 2) + '\n', 'utf8');
console.log('Done. The engine loads in the next Claude Code session (skill: geo-engine:geo).');
