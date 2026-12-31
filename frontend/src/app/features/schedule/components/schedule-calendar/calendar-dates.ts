import holidayJp from '@holiday-jp/holiday_jp';

/** 日付は YYYY-MM-DD、月は YYYY-MM の文字で扱い、端末の時差の影響を受けないようにする。 */
export interface CalendarDay {
  key: string;
  day: number;
  /** 日曜または祝日 */
  isRed: boolean;
  holiday: string;
  nextDay: NextDay;
}

export interface CalendarMonth {
  key: string;
  label: string;
  /** 月曜始まりにするため、1日の前に空けるマスの数 */
  leadingBlanks: readonly number[];
  days: readonly CalendarDay[];
}

export interface NextDay {
  isDayOff: boolean;
  label: string;
}

/** holiday は日曜または祝日 */
export type DayTone = 'weekday' | 'saturday' | 'holiday';

export const WEEKDAY_LABELS = ['月', '火', '水', '木', '金', '土', '日'] as const;

const SATURDAY = 5;
const SUNDAY = 6;
const SUBSTITUTE_HOLIDAY = '振替休日';
const HOLIDAYS: Readonly<Record<string, { readonly name: string } | undefined>> = holidayJp.holidays;

/** 祝日の名前。祝日でなければ空文字。 */
export function holidayName(dateKey: string): string {
  const name = HOLIDAYS[dateKey]?.name ?? '';
  // 「春分の日 振替休日」のように元の祝日の名前が付くので、短くする
  return name.includes(SUBSTITUTE_HOLIDAY) ? SUBSTITUTE_HOLIDAY : name;
}

/** 翌日が休み（土日・祝日）かどうかと、その表示。 */
export function nextDayOf(dateKey: string): NextDay {
  const next = toUtcDate(dateKey);
  next.setUTCDate(next.getUTCDate() + 1);
  const weekday = weekdayIndex(next);
  const holiday = holidayName(toDateKey(next));
  if (holiday) return { isDayOff: true, label: `翌日休み・${holiday}` };
  if (weekday >= SATURDAY) return { isDayOff: true, label: `翌日休み・${WEEKDAY_LABELS[weekday]}曜` };
  return { isDayOff: false, label: `翌日 平日（${WEEKDAY_LABELS[weekday]}）` };
}

export function dateLabel(dateKey: string): string {
  const date = toUtcDate(dateKey);
  return `${date.getUTCMonth() + 1}月${date.getUTCDate()}日（${WEEKDAY_LABELS[weekdayIndex(date)]}）`;
}

/** 日付の色分け。土曜と祝日が重なる日は祝日とする。 */
export function dayTone(dateKey: string): DayTone {
  const weekday = weekdayIndex(toUtcDate(dateKey));
  if (weekday === SUNDAY || holidayName(dateKey)) return 'holiday';
  return weekday === SATURDAY ? 'saturday' : 'weekday';
}

/** ボタンなどの狭い場所に出す、短い日付。 */
export function shortDateLabel(dateKey: string): string {
  return dateLabel(dateKey).replace('月', '/').replace('日（', '（');
}

export function monthOf(dateKey: string): string { return dateKey.slice(0, 'YYYY-MM'.length); }

export function addMonths(monthKey: string, amount: number): string {
  const date = toUtcDate(`${monthKey}-01`);
  date.setUTCMonth(date.getUTCMonth() + amount);
  return monthOf(toDateKey(date));
}

export function buildMonth(monthKey: string): CalendarMonth {
  const date = toUtcDate(`${monthKey}-01`);
  const label = `${date.getUTCFullYear()}年${date.getUTCMonth() + 1}月`;
  const leadingBlanks = Array.from({ length: weekdayIndex(date) }, (_, index) => index);
  const days: CalendarDay[] = [];
  for (; monthOf(toDateKey(date)) === monthKey; date.setUTCDate(date.getUTCDate() + 1)) {
    const key = toDateKey(date);
    const holiday = holidayName(key);
    days.push({
      key,
      day: date.getUTCDate(),
      isRed: dayTone(key) === 'holiday',
      holiday,
      nextDay: nextDayOf(key),
    });
  }
  return { key: monthKey, label, leadingBlanks, days };
}

function toUtcDate(dateKey: string): Date { return new Date(`${dateKey}T00:00:00Z`); }

function toDateKey(date: Date): string { return date.toISOString().slice(0, 'YYYY-MM-DD'.length); }

/** 月曜を 0、日曜を 6 とする曜日の番号。 */
function weekdayIndex(date: Date): number { return (date.getUTCDay() + SUNDAY) % WEEKDAY_LABELS.length; }
