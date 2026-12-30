import { scheduleSourceCategory } from './schedule-source';

describe('scheduleSourceCategory', () => {
  it('申込サイトは、サイトごとに分ける', () => {
    expect(scheduleSourceCategory('https://i2unet.com/event/osaka?hl=ja')).toBe('i2unet');
    expect(scheduleSourceCategory('https://www.p4match.com/game/game_list.php')).toBe('p4match');
  });

  it('それ以外は協会・連盟にする', () => {
    expect(scheduleSourceCategory('https://www.ikeda.in/index.php?youkou-')).toBe('association');
    expect(scheduleSourceCategory('https://example.com/?from=i2unet.com')).toBe('association');
    expect(scheduleSourceCategory('https://not-p4match.com/')).toBe('association');
    expect(scheduleSourceCategory('')).toBe('association');
  });
});
