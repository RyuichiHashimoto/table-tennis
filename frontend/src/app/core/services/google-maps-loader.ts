import { runtimeConfig } from '../config/runtime-config';

const SCRIPT_URL = 'https://maps.googleapis.com/maps/api/js';
const READY_CALLBACK = '__googleMapsReady';

type GoogleMapsWindow = Window & { [READY_CALLBACK]?: () => void; gm_authFailure?: () => void };

let loading: Promise<void> | null = null;

/** 地図を使えるなら true。公開用でキーが無いと、Google のエラー画面になるため使わせない。 */
export function canUseGoogleMaps(): boolean {
  return Boolean(runtimeConfig.googleMapsKey) || !runtimeConfig.isPublic;
}

/**
 * Google マップを読み込む。読み込むのは最初の 1 回だけで、失敗したら次に呼ばれたときにやり直す。
 * onAuthFailure は、キーの誤りや許可していないサイトからの利用を Google が断ったときに呼ばれる。
 */
export function loadGoogleMaps(onAuthFailure: () => void): Promise<void> {
  const target = window as GoogleMapsWindow;
  target.gm_authFailure = onAuthFailure;
  loading ??= new Promise<void>((resolve, reject) => {
    const script = document.createElement('script');
    const params = new URLSearchParams({
      v: 'quarterly',
      language: 'ja',
      region: 'JP',
      loading: 'async',
      callback: READY_CALLBACK,
    });
    if (runtimeConfig.googleMapsKey) params.set('key', runtimeConfig.googleMapsKey);
    target[READY_CALLBACK] = () => resolve();
    script.src = `${SCRIPT_URL}?${params}`;
    script.async = true;
    script.onerror = () => {
      script.remove();
      loading = null;
      reject(new Error('Google マップを読み込めませんでした。'));
    };
    document.head.append(script);
  });
  return loading;
}
