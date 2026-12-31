import { groupByVenue, hasPosition } from './venue-pins';

describe('groupByVenue', () => {
  const large = { venue: '市民体育館 大体育室', latitude: 34.7, longitude: 135.5 };
  const small = { venue: '市民体育館 小体育室', latitude: 34.7, longitude: 135.5 };
  const other = { venue: '卓球センター', latitude: 34.8, longitude: 135.6 };
  const unknown = { venue: '不明', latitude: null, longitude: null };

  it('同じ場所の大会を1本のピンにまとめ、位置が不明な大会は除く', () => {
    const pins = groupByVenue([large, other, small, large, unknown]);
    expect(pins.map((pin) => pin.matches.length)).toEqual([3, 1]);
    expect(pins[0].label).toBe('市民体育館 大体育室・市民体育館 小体育室');
    expect(pins[1].position).toEqual({ lat: 34.8, lng: 135.6 });
  });

  it('位置の有無を見分ける', () => {
    expect([large, unknown].map((match) => hasPosition(match))).toEqual([true, false]);
  });
});
