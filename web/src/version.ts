// The frontend's release, from web/package.json (`cz bump` in web/), fixed at build time.
import pkg from '../package.json';

export const VERSION: string = pkg.version;
