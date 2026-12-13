// The sites release, from pyproject.toml beside web/ (the build runs in web/).
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

const pyproject = readFileSync(join(process.cwd(), '..', 'pyproject.toml'), 'utf8');

export const VERSION = /^version = "([^"]+)"/m.exec(pyproject)?.[1] ?? '';
