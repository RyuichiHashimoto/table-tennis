import { addMonths, buildMonth, dateLabel, dayTone, holidayName, nextDayOf, shortDateLabel } from './calendar-dates';

describe('日程カレンダーの日付', () => {
  it('同じ日曜でも、翌日が祝日か平日かを分ける', () => {
    expect(nextDayOf('2027-01-10')).toEqual({ isDayOff: true, label: '翌日休み・成人の日' });
    expect(nextDayOf('2027-01-17')).toEqual({ isDayOff: false, label: '翌日 平日（月）' });
  });

  it('振替休日を休みとして扱う', () => {
    expect(holidayName('2027-03-22')).toBe('振替休日');
    expect(nextDayOf('2027-03-21')).toEqual({ isDayOff: true, label: '翌日休み・振替休日' });
  });

  it('土曜の翌日は日曜なので休みにする', () => {
    expect(nextDayOf('2027-01-16')).toEqual({ isDayOff: true, label: '翌日休み・日曜' });
  });

  it('年をまたいでも翌日と翌月が正しい', () => {
    expect(nextDayOf('2026-12-31').label).toBe('翌日休み・元日');
    expect(addMonths('2026-12', 1)).toBe('2027-01');
    expect(addMonths('2027-01', -1)).toBe('2026-12');
  });

  it('月曜始まりで月の日数ぶんのマスを作る', () => {
    const january = buildMonth('2027-01');
    expect(january.label).toBe('2027年1月');
    expect(january.leadingBlanks.length).toBe(4);
    expect(january.days.length).toBe(31);
    expect(buildMonth('2028-02').days.length).toBe(29);
    expect(dateLabel('2027-01-10')).toBe('1月10日（日）');
    expect(shortDateLabel('2027-01-10')).toBe('1/10（日）');
    expect(shortDateLabel('2027-01-11')).toBe('1/11（月）');
  });

  it('平日・土曜・日曜と祝日で色を分け、土曜の祝日は祝日にする', () => {
    expect(dayTone('2027-02-05')).toBe('weekday');
    expect(dayTone('2027-02-06')).toBe('saturday');
    expect(dayTone('2027-02-07')).toBe('holiday');
    expect(dayTone('2027-01-11')).toBe('holiday');
    expect(dayTone('2027-05-01')).toBe('saturday');
    expect(dayTone('2026-05-05')).toBe('holiday');
    expect(dayTone('2028-04-29')).toBe('holiday');
  });
});
