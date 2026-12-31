declare global {
  interface Window {
    __env?: {
      API_BASE?: string;
      IS_PUBLIC?: boolean;
      GOOGLE_MAPS_KEY?: string;
    };
  }
}

export const runtimeConfig = {
  apiBase: window.__env?.API_BASE || 'http://localhost:8000',
  /** 公開用なら true。開発者向けの画面と、参照サイトの変更操作を出さない */
  isPublic: window.__env?.IS_PUBLIC === true,
  /** 日程の地図に使う Google マップのキー。無ければ空文字 */
  googleMapsKey: window.__env?.GOOGLE_MAPS_KEY || '',
};

export {};
