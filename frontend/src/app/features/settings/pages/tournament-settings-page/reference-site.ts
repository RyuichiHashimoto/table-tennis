export type FetchStatus = '正常' | '取得失敗' | '未取得';

/** backend の収集元サイト（GET /schedule/sources の1件）。 */
export interface ReferenceSite {
  id: number;
  name: string;
  url: string;
  region: string;
  enabled: boolean;
  memo: string;
  last_fetched_at: string | null;
  last_status: 'ok' | 'error' | null;
  last_error: string | null;
  last_imported: number | null;
  /** 画面の「データ読み込み」で取得中なら true。 */
  fetching: boolean;
}

/** 「データ読み込み」の対象（まだ一度も取得していないサイト）なら true。 */
export function isUnfetched(site: ReferenceSite): boolean {
  return site.last_fetched_at === null;
}

export function fetchStatus(site: ReferenceSite): FetchStatus {
  return site.last_status === 'ok' ? '正常' : site.last_status === 'error' ? '取得失敗' : '未取得';
}

export function fetchStatusClass(site: ReferenceSite): string {
  const status = fetchStatus(site);
  return status === '正常' ? 'status-ok' : status === '取得失敗' ? 'status-error' : 'status-idle';
}

/** 取得結果の補足（保存件数またはエラーの内容）。未取得なら空文字。 */
export function fetchResultDetail(site: ReferenceSite): string {
  if (site.last_status === 'error') return site.last_error ?? '';
  if (site.last_status === 'ok') return `${site.last_imported ?? 0}件を保存`;
  return '';
}

export function lastFetchedLabel(site: ReferenceSite): string {
  if (!site.last_fetched_at) return '—';
  return new Intl.DateTimeFormat('ja-JP', { dateStyle: 'short', timeStyle: 'short' }).format(new Date(site.last_fetched_at));
}
