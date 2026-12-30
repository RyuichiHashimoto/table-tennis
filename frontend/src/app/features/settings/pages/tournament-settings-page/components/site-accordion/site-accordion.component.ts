import { CommonModule } from '@angular/common';
import { Component, EventEmitter, Input, Output } from '@angular/core';
import { ChevronDown, Download, LucideAngularModule } from 'lucide-angular';
import { DeleteIconComponent } from '../../../../../../shared/ui/icon-button/delete-icon/delete-icon.component';
import { ExternalLinkService } from '../../../../../../core/services/external-link.service';
import { EditIconComponent } from '../../../../../../shared/ui/icon-button/edit-icon/edit-icon.component';
import { ReferenceSite, fetchResultDetail, fetchStatus, fetchStatusClass, isUnfetched, lastFetchedLabel } from '../../reference-site';

/** スマホ用の収集元サイト一覧。行をタップすると詳細を開閉する。 */
@Component({
  selector: 'app-site-accordion',
  standalone: true,
  imports: [CommonModule, LucideAngularModule, EditIconComponent, DeleteIconComponent],
  templateUrl: './site-accordion.component.html',
  styleUrl: './site-accordion.component.css',
})
export class SiteAccordionComponent {
  @Input() sites: ReferenceSite[] = [];
  /** false なら、変更の操作を出さない */
  @Input() editable = true;
  @Input() empty = false;
  @Input() emptyMessage = '';
  @Output() enabledToggled = new EventEmitter<ReferenceSite>();
  @Output() fetchRequested = new EventEmitter<ReferenceSite>();
  @Output() editRequested = new EventEmitter<ReferenceSite>();
  @Output() deleteRequested = new EventEmitter<ReferenceSite>();

  readonly ChevronIcon = ChevronDown;
  readonly DownloadIcon = Download;
  readonly status = fetchStatus;
  readonly statusClass = fetchStatusClass;
  readonly resultDetail = fetchResultDetail;
  readonly lastFetched = lastFetchedLabel;
  readonly isUnfetched = isUnfetched;

  private readonly openIds = new Set<number>();

  constructor(readonly externalLink: ExternalLinkService) {}

  isOpen(site: ReferenceSite): boolean {
    return this.openIds.has(site.id);
  }

  toggleOpen(site: ReferenceSite): void {
    if (!this.openIds.delete(site.id)) this.openIds.add(site.id);
  }

  trackById(_index: number, site: ReferenceSite): number {
    return site.id;
  }
}
