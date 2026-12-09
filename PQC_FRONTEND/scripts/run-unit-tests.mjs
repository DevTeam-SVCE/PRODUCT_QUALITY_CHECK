// Runs every src/**/*.test.ts(x) (default) or e2e/**/*.e2e.ts (argument "e2e") with Node's test runner. Node 20 does not expand glob patterns itself and a
// POSIX shell does not expand "**", so `node --test src/**/*.test.tsx` silently missed the component tests.
import { readdirSync, statSync } from 'node:fs';
import { join } from 'node:path';
import { spawnSync } from 'node:child_process';

function find(dir) {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return find(path);
    return pattern.test(name) ? [path] : [];
  });
}

const e2e = process.argv[2] === 'e2e';
const root = e2e ? 'e2e' : 'src';
const pattern = e2e ? /\.e2e\.ts$/ : /\.test\.tsx?$/;
const files = find(root).sort();
if (files.length === 0) {
  console.error(`no test files found under ${root}/`);
  process.exit(1);
}
const result = spawnSync(process.execPath, ['--import', 'tsx', '--test', ...files], { stdio: 'inherit' });
process.exit(result.status ?? 1);
