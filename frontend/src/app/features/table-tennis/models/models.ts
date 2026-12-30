export type Side = 'me' | 'op';
export type RallyResultTag = string;

export interface SetScore {
  myPoints: number;
  opponentPoints: number;
}

export interface Match {
  id: number;
  uuid: string;
  title: string;
  initialServer: Side;
  myPlayerName: string;
  opponentPlayerName: string;
  venue: string;
  eventType: string;
  memo: string;
  bestOf: 5 | 7;
  createdAt: string;
}

export interface Rally {
  id: number;
  matchId: number;
  uuid: string;
  matchUuid: string;
  sortOrder?: number;
  starred?: boolean;
  setNo: number;
  server: Side;
  serveType?: string;
  receiveType: string;
  rallyLenBucket: string;
  pointWinner: Side;
  endReason: string;
  endSide: string;
  my3rd: string;
  my3rdResult: string;
  resultTags: RallyResultTag[];
  tStart?: number;
  tEnd?: number;
  note?: string;
  createdAt: string;
  updatedAt: string;
}

export type PointInsertion = 'start' | 'end' | 'after';

export interface PointMoveHistory {
  operationId: string;
  sourceSetNo: number;
  targetSetNo: number;
  pointIds: number[];
  createdAt: string;
  undoneAt?: string;
}

export interface Segment {
  startSec: number;
  endSec: number;
  durationSec: number;
}

export interface RallySegment extends Segment {
  rallyId: number;
  setNo: number;
}

export interface Summary {
  total: number;
  win: number;
  lose: number;
  winRate: number;
  myServePoints: number;
  myServeWinRate: number;
  opServePoints: number;
  opServeWinRate: number;
}

export type TagPlayerSide = 'me' | 'op' | 'both';
export type TagPhase = 'serve' | 'receive' | 'rally';
export type TagShotType = 'miss' | 'point' | 'any';

export interface RallyTagDefinition {
  id: number;
  tag: RallyResultTag;
  playerSide: TagPlayerSide;
  phase: TagPhase;
  shotType: TagShotType;
  createdAt: string;
  updatedAt: string;
}

export interface ScoringPatternSlice {
  label: string;
  count: number;
  ratio: number;
}

/** 動画ページに並べる、大会ごとの YouTube の再生リスト */
export interface VideoPlaylist {
  id: number;
  url: string;
  title: string;
  /** 日付（yyyy-MM-dd）。初期値は最初の動画の公開日 */
  heldOn?: string;
  thumbnailUrl?: string;
  /** 入っている動画。まだ取得できていなければ undefined */
  videos?: PlaylistVideo[];
}

export interface PlaylistVideo {
  videoId: string;
  title: string;
  durationSec?: number;
}

/** title と heldOn を省くと、YouTube の情報を使う */
export type VideoPlaylistInput = Pick<VideoPlaylist, 'url'> & Partial<Pick<VideoPlaylist, 'title' | 'heldOn'>>;
