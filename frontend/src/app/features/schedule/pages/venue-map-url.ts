const GOOGLE_MAPS_SEARCH_URL = 'https://www.google.com/maps/search/';

/** 会場を Google マップで検索する URL を作る。空の語は除く。 */
export function venueMapUrl(...terms: string[]): string {
  const query = terms.map((term) => term.trim()).filter(Boolean).join(' ');
  return `${GOOGLE_MAPS_SEARCH_URL}?${new URLSearchParams({ api: '1', query })}`;
}
