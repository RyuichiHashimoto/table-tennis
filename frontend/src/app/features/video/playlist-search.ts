import { PlaylistVideo, VideoPlaylist } from '../table-tennis/models/models';

/** 画面に出す再生リストと、その中で出す動画 */
export interface PlaylistSearchResult {
  playlist: VideoPlaylist;
  videos: PlaylistVideo[];
  /** 動画を絞り込んだ結果なら true */
  filtered: boolean;
}

// 前後に対戦者の名前があること。英単語の一部の vs は区切りとみなさない
const VERSUS_PATTERN = /\S\s*(?<![a-z])vs(?![a-z])\.?\s*[^\s.]/;

/** 動画名が「○○ VS △△」の形で区切られているか。大文字・小文字と全角・半角は区別しない。 */
export function hasVersus(title: string): boolean {
  return VERSUS_PATTERN.test(fold(title));
}

/**
 * 動画名の「VS」の左側にある、サークルのメンバー名を集める。動画の多い順に返す。
 * 2台同時の動画は「川本 VS 福岡 & 長田 VS 橿原」のように、1つの動画名に試合が並ぶ。
 */
export function memberNames(videos: PlaylistVideo[]): string[] {
  const counts = new Map<string, number>();
  for (const { title } of videos) {
    for (const name of new Set(leftSideNames(title))) counts.set(name, (counts.get(name) ?? 0) + 1);
  }
  return [...counts].sort(([, a], [, b]) => b - a).map(([name]) => name);
}

function leftSideNames(title: string): string[] {
  if (!hasVersus(title)) return [];
  // 【スロー再生】や (個人) などの補足は、名前ではないので除く
  const text = title.normalize('NFKC').replace(/【[^】]*】|\[[^\]]*\]|\([^)]*\)/g, ' ');
  const beforeVersus = text.split(/(?<![a-z])vs(?![a-z])\.?/i).slice(0, -1);
  return beforeVersus
    .flatMap((part, index) => {
      const names = part.split(/[&、,]/);
      // 2試合目からは、前の試合の相手の名前が先に入っている
      return index === 0 ? names : names.slice(1).slice(-1);
    })
    .flatMap((names) => names.split('・'))
    .map((name) => name.trim())
    .filter(Boolean);
}

/**
 * 選手名と大会名で検索する。空白で区切った語をすべて含むものを返す。
 * 大会名だけで一致したら、その大会の動画をすべて返す。
 */
export function searchPlaylists(playlists: VideoPlaylist[], query: string): PlaylistSearchResult[] {
  const terms = fold(query).split(/\s+/).filter(Boolean);
  return playlists.flatMap((playlist): PlaylistSearchResult[] => {
    const allVideos = playlist.videos ?? [];
    if (includesAll(playlist.title, terms)) return [{ playlist, videos: allVideos, filtered: false }];
    const videos = allVideos.filter((video) => includesAll(`${playlist.title}\n${video.title}`, terms));
    return videos.length ? [{ playlist, videos, filtered: true }] : [];
  });
}

/** 「田中 雅起」と「田中雅起」を同じとみなすため、空白を除いて比べる。 */
function includesAll(text: string, terms: string[]): boolean {
  const target = fold(text).replace(/\s+/g, '');
  return terms.every((term) => target.includes(term));
}

function fold(value: string): string {
  return value.normalize('NFKC').toLocaleLowerCase('ja-JP');
}
