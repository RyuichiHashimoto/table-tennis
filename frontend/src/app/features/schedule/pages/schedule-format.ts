export type ScheduleEventType = 'singles' | 'doubles' | 'team';
/** open: 男女を問わない / men: 男性だけで出られる部がある / mixed: 女性が必ず要る / women: 女性だけ */
export type ScheduleGenderRule = 'open' | 'men' | 'mixed' | 'women' | 'unknown';
export type ScheduleTypeFilter = 'all' | ScheduleEventType;

export interface ScheduleFormat {
  event_types: ScheduleEventType[];
  /** 団体戦の形式。試合順が分かれば DSS、本数だけなら 2D1S */
  team_format: string;
  /** 団体戦の 1 チームの人数 */
  team_size: string;
  gender_rule: ScheduleGenderRule;
}

const TYPE_LABELS: Record<ScheduleEventType, string> = { singles: 'シングルス', doubles: 'ダブルス', team: '団体' };

const GENDER_LABELS: Record<ScheduleGenderRule, string> = {
  open: '男女不問',
  men: '男子の部あり',
  mixed: '女性の参加が必要',
  women: '女性のみ',
  unknown: '男女条件 要確認',
};

export const TYPE_FILTER_OPTIONS: ReadonlyArray<{ label: string; value: ScheduleTypeFilter }> = [
  { label: 'すべて', value: 'all' },
  { label: TYPE_LABELS.singles, value: 'singles' },
  { label: TYPE_LABELS.doubles, value: 'doubles' },
  { label: TYPE_LABELS.team, value: 'team' },
];

/** 男性だけでは出られないと分かっている大会なら false。条件が分からない大会は、見落とさないよう true にする。 */
export function canMenEnter(format: ScheduleFormat): boolean {
  return format.gender_rule !== 'mixed' && format.gender_rule !== 'women';
}

export function matchesType(format: ScheduleFormat, filter: ScheduleTypeFilter): boolean {
  return filter === 'all' || format.event_types.includes(filter);
}

/** 出場形式のチップの文字。団体戦には形式を付ける。 */
export function typeLabel(type: ScheduleEventType, format: ScheduleFormat): string {
  return type === 'team' && format.team_format ? `${TYPE_LABELS.team} ${format.team_format}` : TYPE_LABELS[type];
}

/** 人数と男女の条件。 */
export function entryNote(format: ScheduleFormat): string {
  return [format.team_size, GENDER_LABELS[format.gender_rule]].filter(Boolean).join('・');
}
