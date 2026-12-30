import { A11yModule } from '@angular/cdk/a11y';
import { Clipboard } from '@angular/cdk/clipboard';
import { CommonModule } from '@angular/common';
import { Component, OnInit } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Link, LucideAngularModule } from 'lucide-angular';
import { runtimeConfig } from '../../../core/config/runtime-config';
import { ExternalLinkPrompt, ExternalLinkService } from '../../../core/services/external-link.service';
import { ToastService } from '../../../core/services/toast.service';
import { EyeOffIconComponent } from '../../../shared/ui/icon-button/eye-off-icon/eye-off-icon.component';
import { ConfirmModalComponent } from '../../../shared/ui/modal/confirm-modal/confirm-modal.component';
import { SearchFilterBarComponent } from '../../../shared/ui/search-filter-bar/search-filter-bar.component';
import {
  ScheduleFormat,
  ScheduleTypeFilter,
  TYPE_FILTER_OPTIONS,
  canMenEnter,
  entryNote,
  matchesType,
  typeLabel,
} from './schedule-format';
import { ScheduleSourceCategory, scheduleSourceCategory } from './schedule-source';
import { venueMapUrl } from './venue-map-url';

interface ScheduledMatch extends ScheduleFormat {
  id: number;
  title: string;
  starts_at: string;
  venue: string;
  prefecture: string;
  city: string;
  competition: string;
  source_url: string;
  /** 収集元のページ */
  provider_url: string;
  provider_name: string;
  fetched_at: string;
}

type ScheduleFilter = 'all' | ScheduleSourceCategory;

interface ScheduleGroup {
  key: string;
  label: string;
  matches: ScheduledMatch[];
}

/** 一覧の下に、閉じた状態で置く大会のまとまり */
interface ScheduleExtraSection {
  key: 'unknownType' | 'excluded' | 'hidden';
  label: string;
  matches: ScheduledMatch[];
}

@Component({
  selector: 'app-schedule-page',
  standalone: true,
  imports: [
    CommonModule,
    FormsModule,
    A11yModule,
    LucideAngularModule,
    ConfirmModalComponent,
    EyeOffIconComponent,
    SearchFilterBarComponent,
  ],
  templateUrl: './schedule-page.component.html',
  styleUrl: './schedule-page.component.css',
})
export class SchedulePageComponent implements OnInit {
  matches: ScheduledMatch[] = [];
  hiddenMatches: ScheduledMatch[] = [];
  pendingHide: ScheduledMatch | null = null;
  updatingId: number | null = null;
  loading = false;
  error = '';
  searchQuery = '';
  showFilters = true;
  activeFilter: ScheduleFilter = 'all';
  activeType: ScheduleTypeFilter = 'all';
  readonly openSections = new Set<ScheduleExtraSection['key']>();

  readonly filterOptions: ReadonlyArray<{ label: string; value: ScheduleFilter }> = [
    { label: 'すべて', value: 'all' },
    { label: '協会・連盟', value: 'association' },
    { label: 'P4match', value: 'p4match' },
    { label: 'i2u', value: 'i2unet' },
  ];
  readonly typeOptions = TYPE_FILTER_OPTIONS;
  readonly typeLabel = typeLabel;
  readonly entryNote = entryNote;
  readonly LinkIcon = Link;

  constructor(
    readonly externalLink: ExternalLinkService,
    private readonly clipboard: Clipboard,
    private readonly toast: ToastService,
  ) {}

  get groupedMatches(): ScheduleGroup[] {
    const filtered = this.searchedMatches.filter((match) => canMenEnter(match) && matchesType(match, this.activeType));

    const groups = new Map<string, ScheduledMatch[]>();
    for (const match of filtered) {
      const key = this.formatDateKey(match.starts_at);
      const existing = groups.get(key) ?? [];
      existing.push(match);
      groups.set(key, existing);
    }

    return Array.from(groups, ([key, matches]) => ({
      key,
      label: this.formatDateLabel(matches[0].starts_at),
      matches,
    }));
  }

  /** 一覧に出さなかった大会。検索と情報源の条件に合うものだけを、理由ごとに分ける。 */
  get extraSections(): ScheduleExtraSection[] {
    const searched = this.searchedMatches;
    const unknownType =
      this.activeType === 'all' ? [] : searched.filter((match) => canMenEnter(match) && !match.event_types.length);
    const sections: ScheduleExtraSection[] = [
      { key: 'unknownType', label: '種目が不明な大会', matches: unknownType },
      { key: 'excluded', label: '男性のみでは出られない大会', matches: searched.filter((match) => !canMenEnter(match)) },
      { key: 'hidden', label: '非表示にした日程', matches: this.hiddenMatches },
    ];
    return sections.filter((section) => section.matches.length);
  }

  toggleSection(key: ScheduleExtraSection['key']): void {
    if (!this.openSections.delete(key)) this.openSections.add(key);
  }

  trackBySection(_index: number, section: ScheduleExtraSection): string { return section.key; }

  trackById(_index: number, match: ScheduledMatch): number { return match.id; }

  /** 画面の更新のたびに一覧を作り直して、フォーカスが外れるのを防ぐ。 */
  trackByKey(_index: number, group: ScheduleGroup): string { return group.key; }

  async ngOnInit(): Promise<void> { await this.load(); }

  mapUrl(match: ScheduledMatch): string { return venueMapUrl(match.venue, match.prefecture + match.city); }

  mapPrompt(match: ScheduledMatch): ExternalLinkPrompt {
    return { title: 'Googleマップを開く？', message: `${match.title}\n${match.venue}` };
  }

  locationLabel(match: ScheduledMatch): string {
    return [match.prefecture, match.city].filter(Boolean).join(' ') || '所在地不明';
  }

  formatDate(value: string): string { return this.formatDateLabel(value); }

  /** 大会ページの URL をコピーする。CDK を使うのは、http で開いたスマホでも動くようにするため。 */
  copyLink(match: ScheduledMatch): void {
    const copied = this.clipboard.copy(match.source_url);
    this.toast.show(copied ? 'リンクをコピーしました' : 'リンクをコピーできませんでした');
  }

  hideMessage(match: ScheduledMatch): string {
    return `${match.title}\n「非表示にした日程」から戻せます。`;
  }

  confirmHide(match: ScheduledMatch): void {
    this.pendingHide = null;
    void this.setHidden(match, true);
  }

  /** 大会を非表示にする、または表示に戻す。 */
  async setHidden(match: ScheduledMatch, hidden: boolean): Promise<void> {
    if (this.updatingId !== null) return;
    this.updatingId = match.id;
    this.error = '';
    try {
      await this.request<ScheduledMatch>(`/schedule/${match.id}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ hidden }),
      });
      const [from, to] = hidden ? [this.matches, this.hiddenMatches] : [this.hiddenMatches, this.matches];
      const removed = from.filter((item) => item.id !== match.id);
      const added = [...to, match].sort((a, b) => Date.parse(a.starts_at) - Date.parse(b.starts_at));
      [this.matches, this.hiddenMatches] = hidden ? [removed, added] : [added, removed];
    } catch (error) {
      this.error = error instanceof Error ? error.message : '表示の設定を変更できませんでした。';
    } finally {
      this.updatingId = null;
    }
  }

  private formatDateKey(value: string): string {
    const parts = new Intl.DateTimeFormat('en-CA', {
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
    }).formatToParts(new Date(value));
    const part = (type: Intl.DateTimeFormatPartTypes) => parts.find((item) => item.type === type)?.value ?? '';
    return `${part('year')}-${part('month')}-${part('day')}`;
  }

  private formatDateLabel(value: string): string {
    const parts = new Intl.DateTimeFormat('ja-JP', {
      month: 'numeric',
      day: 'numeric',
      weekday: 'short',
    }).formatToParts(new Date(value));
    const part = (type: Intl.DateTimeFormatPartTypes) => parts.find((item) => item.type === type)?.value ?? '';
    return `${part('month')}月${part('day')}日（${part('weekday')}）`;
  }

  /** 検索の文字と情報源で絞り込んだ大会。 */
  private get searchedMatches(): ScheduledMatch[] {
    const query = this.normalize(this.searchQuery);
    return this.matches.filter((match) => {
      const searchable = this.normalize(
        `${match.title} ${match.provider_name} ${match.competition} ${match.team_format} ${match.venue} ${match.prefecture}${match.city}`,
      );
      return (!query || searchable.includes(query)) && this.matchesFilter(match);
    });
  }

  private matchesFilter(match: ScheduledMatch): boolean {
    return this.activeFilter === 'all' || scheduleSourceCategory(match.provider_url) === this.activeFilter;
  }

  private normalize(value: string): string {
    return value.normalize('NFKC').toLocaleLowerCase('ja-JP').trim();
  }

  private async load(): Promise<void> {
    this.loading = true;
    this.error = '';
    try {
      [this.matches, this.hiddenMatches] = await Promise.all([
        this.request<ScheduledMatch[]>('/schedule'),
        this.request<ScheduledMatch[]>('/schedule?hidden=true'),
      ]);
    } catch (error) {
      this.error = error instanceof Error ? error.message : '日程を読み込めませんでした。';
    } finally {
      this.loading = false;
    }
  }

  private async request<T>(path: string, init?: RequestInit): Promise<T> {
    const response = await fetch(`${runtimeConfig.apiBase}${path}`, init);
    if (!response.ok) {
      const body = await response.json().catch(() => ({}));
      throw new Error(body.detail || `API error (${response.status})`);
    }
    return response.json() as Promise<T>;
  }
}
