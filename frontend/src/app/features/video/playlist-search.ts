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
