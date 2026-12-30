import { Injectable } from '@angular/core';

export interface ExternalLinkRequest {
  url: string;
  message: string;
}

const ALLOWED_PROTOCOLS: ReadonlyArray<string> = ['http:', 'https:'];

/** 外部サイトを開く前の確認を受け付ける。確認画面は AppComponent に1つだけ置く。 */
@Injectable({ providedIn: 'root' })
export class ExternalLinkService {
  pending: ExternalLinkRequest | null = null;

  /** 確認画面を出す。siteLabel を省くと「外部サイト（ドメイン）」と表示する。 */
  request(url: string, siteLabel = ''): void {
    const target = this.parse(url);
    // http(s) 以外（javascript: など）は開かない
    if (!target) return;
    this.pending = {
      url: target.href,
      message: `${siteLabel || `外部サイト（${target.hostname}）`}を開きますか？`,
    };
  }

  confirm(): void {
    const target = this.pending;
    this.pending = null;
    if (target) window.open(target.url, '_blank', 'noopener,noreferrer');
  }

  cancel(): void {
    this.pending = null;
  }

  private parse(url: string): URL | null {
    if (!URL.canParse(url)) return null;
    const parsed = new URL(url);
    return ALLOWED_PROTOCOLS.includes(parsed.protocol) ? parsed : null;
  }
}
