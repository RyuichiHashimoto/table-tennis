export type ScheduleSourceCategory = 'i2unet' | 'p4match' | 'association';

const DOMAIN_CATEGORIES: ReadonlyArray<{ domain: string; category: ScheduleSourceCategory }> = [
  { domain: 'i2unet.com', category: 'i2unet' },
  { domain: 'p4match.com', category: 'p4match' },
];

/** 収集元の URL から分類を決める。大会の申込サイト以外は、協会・連盟とみなす。 */
export function scheduleSourceCategory(providerUrl: string): ScheduleSourceCategory {
  const host = URL.canParse(providerUrl) ? new URL(providerUrl).hostname : '';
  const matched = DOMAIN_CATEGORIES.find(({ domain }) => host === domain || host.endsWith(`.${domain}`));
  return matched?.category ?? 'association';
}

export type ScheduleSourceFilter = 'all' | ScheduleSourceCategory;

export const SOURCE_FILTER_OPTIONS: ReadonlyArray<{ label: string; value: ScheduleSourceFilter }> = [
  { label: 'すべて', value: 'all' },
  { label: '協会・連盟', value: 'association' },
  { label: 'P4match', value: 'p4match' },
  { label: 'i2u', value: 'i2unet' },
];
