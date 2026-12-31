export type ScheduleViewMode = 'list' | 'map';

export const VIEW_MODE_OPTIONS: ReadonlyArray<{ label: string; value: ScheduleViewMode }> = [
  { label: 'リスト', value: 'list' },
  { label: '地図', value: 'map' },
];

const STORAGE_KEY = 'tt_analyzer_schedule_view';

/** 前回選んだ表示方法を読む。無ければリスト。 */
export function loadViewMode(): ScheduleViewMode {
  try {
    return localStorage.getItem(STORAGE_KEY) === 'map' ? 'map' : 'list';
  } catch {
    // 保存を禁止しているブラウザでは、毎回リストから始める
    return 'list';
  }
}

export function saveViewMode(mode: ScheduleViewMode): void {
  try {
    localStorage.setItem(STORAGE_KEY, mode);
  } catch {
    // 保存できなくても、今の画面の切り替えには影響しない
  }
}
