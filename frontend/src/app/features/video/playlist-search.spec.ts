import { VideoPlaylist } from '../table-tennis/models/models';
import { hasVersus, memberNames, searchPlaylists } from './playlist-search';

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

describe('memberNames', () => {
  const names = (...titles: string[]) => memberNames(titles.map((title, index) => ({ videoId: `${index}`, title })));

  it('VSの左側の名前を、重複なしで動画の多い順に返す', () => {
    expect(names('由谷 VS 田中 雅起 (個人)', '橋本 VS 亀谷 尚宏', '橋本 vs 由谷')).toEqual(['橋本', '由谷']);
  });

  it('ダブルスは1人ずつに分ける', () => {
    expect(names('由谷・川本 VS 澤田・木村（カイザースTTC）')).toEqual(['由谷', '川本']);
  });

  it('2台同時の動画は、両方の試合から取り出す', () => {
    expect(names('【川本・長田】川本 VS 入山耕己（ポイント：1804）& 長田 VS 下尾剛史')).toEqual(['川本', '長田']);
    expect(names('[由谷、川本2台同時] 由谷 VS 藤本竜一(個人)、 川本 VS 松永 侑樹(酒クズ)')).toEqual(['由谷', '川本']);
  });

  it('補足の表記は名前に含めない', () => {
    expect(names('【スロー再生】川本 VS 澤田征治', '[最終セットのみ]長田 VS 森 大知')).toEqual(['川本', '長田']);
  });

  it('VSで区切られていない動画は無視する', () => {
    expect(names('表彰式', 'VS 田中', '由谷 VS')).toEqual([]);
  });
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
