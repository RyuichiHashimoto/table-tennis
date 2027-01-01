export type ScheduleViewMode = 'list' | 'map';

export const VIEW_MODE_OPTIONS: ReadonlyArray<{ label: string; value: ScheduleViewMode }> = [
  { label: 'リスト', value: 'list' },
  { label: '地図', value: 'map' },
];
