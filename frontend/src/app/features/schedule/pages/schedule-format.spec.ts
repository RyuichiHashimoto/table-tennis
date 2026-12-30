import { ScheduleFormat, canMenEnter, entryNote, matchesType, typeLabel } from './schedule-format';

function format(values: Partial<ScheduleFormat> = {}): ScheduleFormat {
  return { event_types: [], team_format: '', team_size: '', gender_rule: 'unknown', ...values };
}

describe('日程の種目と参加の条件', () => {
  it('男性だけで出られないと分かる大会だけを外す', () => {
    expect((['open', 'men', 'unknown'] as const).every((rule) => canMenEnter(format({ gender_rule: rule })))).toBe(true);
    expect((['mixed', 'women'] as const).some((rule) => canMenEnter(format({ gender_rule: rule })))).toBe(false);
  });

  it('複数の種目がある大会は、どの種目で絞り込んでも出す', () => {
    const both = format({ event_types: ['singles', 'doubles'] });
    expect(matchesType(both, 'singles')).toBe(true);
    expect(matchesType(both, 'doubles')).toBe(true);
    expect(matchesType(both, 'team')).toBe(false);
  });

  it('種目が不明な大会は「すべて」にだけ出す', () => {
    expect(matchesType(format(), 'all')).toBe(true);
    expect(matchesType(format(), 'team')).toBe(false);
  });

  it('団体戦には形式と人数を付ける', () => {
    const team = format({ event_types: ['team'], team_format: 'DDD', team_size: '3〜6人', gender_rule: 'open' });
    expect(typeLabel('team', team)).toBe('団体 DDD');
    expect(entryNote(team)).toBe('3〜6人・男女不問');
    expect(typeLabel('team', format({ event_types: ['team'] }))).toBe('団体');
    expect(entryNote(format())).toBe('男女条件 要確認');
  });
});
