import { venueMapUrl } from './venue-map-url';

describe('venueMapUrl', () => {
  it('会場と所在地で検索し、空の語は除く', () => {
    const url = new URL(venueMapUrl('A&B 体育館', '大阪府', ''));
    expect(url.origin + url.pathname).toBe('https://www.google.com/maps/search/');
    expect(url.searchParams.get('query')).toBe('A&B 体育館 大阪府');
  });
});
