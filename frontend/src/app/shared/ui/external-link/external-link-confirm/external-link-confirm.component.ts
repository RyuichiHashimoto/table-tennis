import { AfterViewChecked, Component, ElementRef, HostListener } from '@angular/core';
import { ConfirmModalComponent } from '../../modal/confirm-modal/confirm-modal.component';
import { ExternalLinkService } from '../external-link.service';

/** 外部サイトを開く前の確認画面。 */
@Component({
  selector: 'app-external-link-confirm',
  standalone: true,
  imports: [ConfirmModalComponent],
  templateUrl: './external-link-confirm.component.html',
  styleUrl: './external-link-confirm.component.css',
})
export class ExternalLinkConfirmComponent implements AfterViewChecked {
  private wasOpen = false;
  private previousFocus: HTMLElement | null = null;

  constructor(
    readonly externalLink: ExternalLinkService,
    private readonly element: ElementRef<HTMLElement>,
  ) {}

  /** キーボードで続けて操作できるよう、開いたら確認画面へ、閉じたら元のリンクへフォーカスを移す。 */
  ngAfterViewChecked(): void {
    const isOpen = this.externalLink.pending !== null;
    if (isOpen === this.wasOpen) return;
    this.wasOpen = isOpen;
    if (isOpen) {
      this.previousFocus = document.activeElement as HTMLElement | null;
      this.element.nativeElement.querySelector<HTMLElement>('button')?.focus();
    } else {
      this.previousFocus?.focus();
      this.previousFocus = null;
    }
  }

  @HostListener('document:keydown.escape')
  onEscape(): void {
    this.externalLink.cancel();
  }
}
