import { Directive, ElementRef, HostListener, Input } from '@angular/core';
import { ExternalLinkService } from './external-link.service';

const MIDDLE_BUTTON = 1;

/** 外部サイトへのリンクに付けると、移動する前に確認画面を出す。値には開く先の名前を渡せる。 */
@Directive({
  selector: 'a[appExternalLink]',
  standalone: true,
})
export class ExternalLinkDirective {
  @Input('appExternalLink') siteLabel = '';

  constructor(
    private readonly element: ElementRef<HTMLAnchorElement>,
    private readonly externalLink: ExternalLinkService,
  ) {}

  @HostListener('click', ['$event'])
  onClick(event: MouseEvent): void {
    event.preventDefault();
    this.externalLink.request(this.element.nativeElement.href, this.siteLabel);
  }

  /** 中央ボタンのクリックでも、確認せずに開かないようにする。 */
  @HostListener('auxclick', ['$event'])
  onAuxClick(event: MouseEvent): void {
    if (event.button === MIDDLE_BUTTON) this.onClick(event);
  }
}
