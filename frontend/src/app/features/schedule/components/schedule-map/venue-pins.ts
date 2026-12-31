export interface VenueMatch {
  venue: string;
  latitude: number | null;
  longitude: number | null;
}

/** 地図のピン1本ぶん。同じ場所の大会をまとめる */
export interface VenuePin<T extends VenueMatch = VenueMatch> {
  key: string;
  /** ピンの場所にある会場名。大体育室と小体育室のように複数になることがある */
  label: string;
  position: { lat: number; lng: number };
  matches: T[];
}

/** 大会を場所ごとにまとめる。位置が分からない大会は除く。 */
export function groupByVenue<T extends VenueMatch>(matches: readonly T[]): VenuePin<T>[] {
  const pins = new Map<string, VenuePin<T>>();
  for (const match of matches) {
    if (!hasPosition(match)) continue;
    const key = `${match.latitude},${match.longitude}`;
    const pin = pins.get(key);
    if (pin) {
      pin.matches.push(match);
      pin.label = [...new Set(pin.matches.map((item) => item.venue))].join('・');
    } else {
      const position = { lat: match.latitude, lng: match.longitude };
      pins.set(key, { key, label: match.venue, position, matches: [match] });
    }
  }
  return [...pins.values()];
}

export function hasPosition<T extends VenueMatch>(match: T): match is T & { latitude: number; longitude: number } {
  return match.latitude !== null && match.longitude !== null;
}
