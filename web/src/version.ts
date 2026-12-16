// The frontend's release, from web/package.json (release-please bumps it), fixed at build time.
import pkg from '../package.json';

export const VERSION: string = pkg.version;
