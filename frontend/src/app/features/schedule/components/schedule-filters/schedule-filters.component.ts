import { CommonModule } from '@angular/common';
import { Component, EventEmitter, Input, Output } from '@angular/core';
import { ScheduleTypeFilter, TYPE_FILTER_OPTIONS } from '../../pages/schedule-format';
import { SOURCE_FILTER_OPTIONS, ScheduleSourceFilter } from '../../pages/schedule-source';
import { shortDateLabel } from '../schedule-calendar/calendar-dates';
import { ScheduleCalendarComponent } from '../schedule-calendar/schedule-calendar.component';

/** 出場形式を絞り込んでいないときに、何が含まれるか分かるように出す文字 */
const ALL_TYPES_LABEL = '単・複・団体';

type FilterMenu = 'source' | 'type' | 'calendar';

/** 主催・出場形式・カレンダーの絞り込み。今の設定をボタンに出し、押したものだけを下に開く。 */
@Component({
  selector: 'app-schedule-filters',
  standalone: true,
  imports: [CommonModule, ScheduleCalendarComponent],
  templateUrl: './schedule-filters.component.html',
  styleUrl: './schedule-filters.component.css',
})
export class ScheduleFiltersComponent {
  @Input() source: ScheduleSourceFilter = 'all';
  @Input() type: ScheduleTypeFilter = 'all';
  /** 選んでいる日（YYYY-MM-DD） */
  @Input() selectedDates: readonly string[] = [];
  /** 日付ごとの大会の件数 */
  @Input() counts: ReadonlyMap<string, number> = new Map();
  /** カレンダーで移動できる月の範囲（YYYY-MM）。大会がなければ null */
  @Input() monthRange: { first: string; last: string } | null = null;
  @Output() sourceChange = new EventEmitter<ScheduleSourceFilter>();
  @Output() typeChange = new EventEmitter<ScheduleTypeFilter>();
  @Output() selectedDatesChange = new EventEmitter<readonly string[]>();

  openMenu: FilterMenu | null = null;

  readonly sourceOptions = SOURCE_FILTER_OPTIONS;
  readonly typeOptions = TYPE_FILTER_OPTIONS;

  /** 閉じたあとにフォーカスを戻す、開くときに押したボタン */
  private trigger: HTMLElement | null = null;

  get sourceLabel(): string { return this.labelOf(this.sourceOptions, this.source); }

  get typeLabel(): string {
    return this.type === 'all' ? ALL_TYPES_LABEL : this.labelOf(this.typeOptions, this.type);
  }

  get datesLabel(): string {
    if (!this.selectedDates.length) return '指定なし';
    return this.selectedDates.length === 1 ? shortDateLabel(this.selectedDates[0]) : `${this.selectedDates.length}日選択`;
  }

  toggleMenu(menu: FilterMenu, trigger: HTMLElement): void {
    this.trigger = trigger;
    this.openMenu = this.openMenu === menu ? null : menu;
  }

  selectSource(source: ScheduleSourceFilter): void {
    this.sourceChange.emit(source);
    this.close();
  }

  selectType(type: ScheduleTypeFilter): void {
    this.typeChange.emit(type);
    this.close();
  }

  close(): void {
    if (this.openMenu === null) return;
    this.openMenu = null;
    this.trigger?.focus();
  }

  private labelOf(options: ReadonlyArray<{ label: string; value: string }>, value: string): string {
    return options.find((option) => option.value === value)?.label ?? '';
  }
}
