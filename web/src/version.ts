// The sites release, from pyproject.toml beside web/, fixed at build time.
import pyproject from '../../pyproject.toml?raw';

export const VERSION = /^version = "([^"]+)"/m.exec(pyproject)?.[1] ?? '';
