import { A11yModule } from '@angular/cdk/a11y';
import { CommonModule } from '@angular/common';
import { Component, OnInit } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { runtimeConfig } from '../../../core/config/runtime-config';
import { ExternalLinkPrompt, ExternalLinkService } from '../../../core/services/external-link.service';
import { EyeOffIconComponent } from '../../../shared/ui/icon-button/eye-off-icon/eye-off-icon.component';
import { ConfirmModalComponent } from '../../../shared/ui/modal/confirm-modal/confirm-modal.component';
import { SearchFilterBarComponent } from '../../../shared/ui/search-filter-bar/search-filter-bar.component';
import { venueMapUrl } from './venue-map-url';

interface ScheduledMatch {
  id: number;
  title: string;
  starts_at: string;
  venue: string;
  prefecture: string;
  city: string;
  competition: string;
  source_url: string;
  fetched_at: string;
}

type ScheduleFilter = 'all' | 'singles' | 'doubles' | 'team';

interface ScheduleGroup {
  key: string;
  label: string;
  matches: ScheduledMatch[];
}

@Component({
  selector: 'app-schedule-page',
  standalone: true,
  imports: [CommonModule, FormsModule, A11yModule, ConfirmModalComponent, EyeOffIconComponent, SearchFilterBarComponent],
  templateUrl: './schedule-page.component.html',
  styleUrl: './schedule-page.component.css',
})
export class SchedulePageComponent implements OnInit {
  matches: ScheduledMatch[] = [];
  hiddenMatches: ScheduledMatch[] = [];
  showHidden = false;
  pendingHide: ScheduledMatch | null = null;
  updatingId: number | null = null;
  loading = false;
  error = '';
  searchQuery = '';
  showFilters = true;
  activeFilter: ScheduleFilter = 'all';

  readonly filterOptions: ReadonlyArray<{ label: string; value: ScheduleFilter }> = [
    { label: 'すべて', value: 'all' },
    { label: 'シングル', value: 'singles' },
    { label: 'ダブルス', value: 'doubles' },
    { label: '団体', value: 'team' },
  ];

  constructor(readonly externalLink: ExternalLinkService) {}

  get groupedMatches(): ScheduleGroup[] {
    const query = this.normalize(this.searchQuery);
    const filtered = this.matches.filter((match) => {
      const searchable = this.normalize(`${match.title} ${match.competition} ${match.venue} ${match.prefecture}${match.city}`);
      return (!query || searchable.includes(query)) && this.matchesFilter(searchable);
    });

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

  /** 画面の更新のたびに一覧を作り直して、フォーカスが外れるのを防ぐ。 */
  trackByKey(_index: number, group: ScheduleGroup): string { return group.key; }

  async ngOnInit(): Promise<void> { await this.load(); }

  formatTime(value: string): string {
    return new Intl.DateTimeFormat('ja-JP', {
      hour: '2-digit',
      minute: '2-digit',
      hour12: false,
    }).format(new Date(value));
  }

  mapUrl(match: ScheduledMatch): string { return venueMapUrl(match.venue, match.prefecture + match.city); }

  mapPrompt(match: ScheduledMatch): ExternalLinkPrompt {
    return { title: 'Googleマップを開く？', message: `${match.title}\n${match.venue}` };
  }

  locationLabel(match: ScheduledMatch): string {
    return [match.prefecture, match.city].filter(Boolean).join(' ') || '所在地不明';
  }

  formatDate(value: string): string { return this.formatDateLabel(value); }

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

  private matchesFilter(searchable: string): boolean {
    switch (this.activeFilter) {
      case 'singles': return searchable.includes('シングル');
      case 'doubles': return searchable.includes('ダブル');
      case 'team': return searchable.includes('団体');
      default: return true;
    }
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
