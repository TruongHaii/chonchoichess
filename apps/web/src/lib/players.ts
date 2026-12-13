/** A player is named `name` on Chess.com and `lichess:name` on Lichess, in addresses, storage and the API. */
export type Site = 'chesscom' | 'lichess';

export const siteOf = (key: string): Site => (key.startsWith('lichess:') ? 'lichess' : 'chesscom');
export const bareName = (key: string) => key.replace(/^lichess:/, '');
export const keyFor = (site: Site, name: string) => (site === 'lichess' ? `lichess:${name}` : name);
export const siteName = (site: Site) => (site === 'lichess' ? 'Lichess' : 'Chess.com');

const NAMES: Record<Site, RegExp> = { chesscom: /^[a-z0-9_-]{2,30}$/, lichess: /^[a-z0-9][a-z0-9_-]{0,28}[a-z0-9]$/ };
export const validName = (site: Site, name: string) => NAMES[site].test(name);
