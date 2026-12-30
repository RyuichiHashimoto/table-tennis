import { Injectable } from '@angular/core';

/** 確認画面に出すタイトルと本文 */
export interface ExternalLinkPrompt {
  title: string;
  message: string;
}

export interface ExternalLinkRequest extends ExternalLinkPrompt {
  url: string;
}

const ALLOWED_PROTOCOLS: ReadonlyArray<string> = ['http:', 'https:'];
const MIDDLE_BUTTON = 1;

/** 外部サイトを開く前の確認を受け付ける。確認画面には、AppComponent に置いた既存の app-confirm-modal を使う。 */
@Injectable({ providedIn: 'root' })
export class ExternalLinkService {
  pending: ExternalLinkRequest | null = null;

  /** リンクの click / auxclick から呼ぶ。そのまま開くのを止めて、確認画面を出す。 */
  onLinkClick(event: MouseEvent, prompt?: ExternalLinkPrompt): void {
    // auxclick は右クリックでも起きるので、中央ボタンだけを扱う
    if (event.type === 'auxclick' && event.button !== MIDDLE_BUTTON) return;
    event.preventDefault();
    this.request((event.currentTarget as HTMLAnchorElement).href, prompt);
  }

  /** 確認画面を出す。prompt を省くとドメインを表示する。 */
  request(url: string, prompt?: ExternalLinkPrompt): void {
    const target = this.parse(url);
    // http(s) 以外（javascript: など）は開かない
    if (!target) return;
    this.pending = {
      url: target.href,
      title: prompt?.title ?? '外部サイトへ移動',
      message: prompt?.message ?? `${target.hostname}\nこのサイトを開きますか？`,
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
