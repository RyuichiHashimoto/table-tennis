import { VideoPlaylist } from '../table-tennis/models/models';
import { hasVersus, searchPlaylists } from './playlist-search';

describe('hasVersus', () => {
  [
    '由谷 VS 田中 雅起 (個人)',
    '安井 vs 中村 (ラクーン)',
    '川本 ＶＳ 今村竜',
    '長田VS森',
    '【川本・長田】川本 VS 福岡絢斗 & 長田 VS 橿原宏和',
  ].forEach((title) => it(`区切られている: ${title}`, () => expect(hasVersus(title)).toBeTrue()));

  ['表彰式', '由谷 田中', 'VS 田中', '由谷 VS', 'canvas 練習', ''].forEach((title) =>
    it(`区切られていない: ${title}`, () => expect(hasVersus(title)).toBeFalse()),
  );
});

describe('searchPlaylists', () => {
  const playlist = (id: number, title: string, videos?: string[]): VideoPlaylist => ({
    id,
    title,
    url: '',
    videos: videos?.map((name, index) => ({ videoId: `${id}-${index}`, title: name })),
  });
  const playlists = [
    playlist(1, '第50回くにえだ杯', ['由谷 VS 田中 雅起 (個人)', '橋本 VS 亀谷 尚宏']),
    playlist(2, '羽曳野レーティング', ['長田 VS 森大知', '橋本 VS 植田哲']),
    playlist(3, '未取得の大会'),
  ];
  const search = (query: string) =>
    searchPlaylists(playlists, query).map((result) => [result.playlist.id, result.videos.length, result.filtered]);

  it('空なら、すべて返す', () => {
    expect(search(' ')).toEqual([[1, 2, false], [2, 2, false], [3, 0, false]]);
  });

  it('選手名で、大会をまたいで動画を絞り込む', () => {
    expect(search('橋本')).toEqual([[1, 1, true], [2, 1, true]]);
  });

  it('姓名の間の空白の有無を区別しない', () => {
    expect(search('田中雅起')).toEqual([[1, 1, true]]);
    expect(search('森　大知')).toEqual([[2, 1, true]]);
  });

  it('大会名だけなら全動画、選手名も入れると絞り込む', () => {
    expect(search('くにえだ')).toEqual([[1, 2, false]]);
    expect(search('くにえだ 橋本')).toEqual([[1, 1, true]]);
  });

  it('一致しなければ空', () => {
    expect(search('該当なし')).toEqual([]);
  });
});
