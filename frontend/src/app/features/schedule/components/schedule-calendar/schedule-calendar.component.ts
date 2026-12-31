import { CommonModule } from '@angular/common';
import { Component, EventEmitter, Input, OnChanges, Output } from '@angular/core';
import { ChevronLeft, ChevronRight, LucideAngularModule } from 'lucide-angular';
import { CalendarDay, CalendarMonth, WEEKDAY_LABELS, addMonths, buildMonth, dateLabel } from './calendar-dates';

/** 大会のある日が分かる月カレンダー。広い画面では2か月を並べる。 */
@Component({
  selector: 'app-schedule-calendar',
  standalone: true,
  imports: [CommonModule, LucideAngularModule],
  templateUrl: './schedule-calendar.component.html',
  styleUrl: './schedule-calendar.component.css',
})
export class ScheduleCalendarComponent implements OnChanges {
  /** 日付ごとの大会の件数 */
  @Input({ required: true }) counts: ReadonlyMap<string, number> = new Map();
  /** 移動できる最初の月と最後の月（YYYY-MM） */
  @Input({ required: true }) firstMonth = '';
  @Input({ required: true }) lastMonth = '';
  /** 選んでいる日（YYYY-MM-DD）。日付順に並べる */
  @Input() selectedDates: readonly string[] = [];
  @Output() selectedDatesChange = new EventEmitter<readonly string[]>();

  /** 2か月目は、狭い画面では CSS で隠す */
  months: CalendarMonth[] = [];

  readonly weekdays = WEEKDAY_LABELS;
  readonly PreviousIcon = ChevronLeft;
  readonly NextIcon = ChevronRight;

  private currentMonth = '';

  get canGoPrevious(): boolean { return this.currentMonth > this.firstMonth; }

  get canGoNext(): boolean { return this.currentMonth < this.lastMonth; }

  ngOnChanges(): void {
    const isInRange = this.currentMonth >= this.firstMonth && this.currentMonth <= this.lastMonth;
    if (!isInRange) this.showMonth(this.firstMonth);
  }

  moveMonth(amount: number): void { this.showMonth(addMonths(this.currentMonth, amount)); }

  /** 押した日を選択に加える。選んでいる日なら、その日だけを選択から外す。 */
  toggleDate(day: CalendarDay): void {
    this.selectedDatesChange.emit(
      this.isSelected(day)
        ? this.selectedDates.filter((date) => date !== day.key)
        : [...this.selectedDates, day.key].sort(),
    );
  }

  isSelected(day: CalendarDay): boolean { return this.selectedDates.includes(day.key); }

  /** 条件を変えて0件になっても、選んでいる日は解除できるように押せるままにする。 */
  isDisabled(day: CalendarDay): boolean { return !this.counts.has(day.key) && !this.isSelected(day); }

  dayLabel(day: CalendarDay): string {
    return [dateLabel(day.key), day.holiday, `${this.counts.get(day.key) ?? 0}件`, day.nextDay.label]
      .filter(Boolean)
      .join(' ');
  }

  trackByKey(_index: number, item: { key: string }): string { return item.key; }

  private showMonth(monthKey: string): void {
    this.currentMonth = monthKey;
    this.months = [monthKey, addMonths(monthKey, 1)].map(buildMonth);
  }
}
