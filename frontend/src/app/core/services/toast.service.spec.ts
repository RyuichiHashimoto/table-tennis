import { fakeAsync, tick } from '@angular/core/testing';
import { ToastService } from './toast.service';

describe('ToastService', () => {
  it('表示して、しばらくすると自動で消える', fakeAsync(() => {
    const service = new ToastService();
    service.show('リンクをコピーしました');
    expect(service.message).toBe('リンクをコピーしました');
    expect(service.visible).toBeTrue();
    tick(2000);
    expect(service.visible).toBeFalse();
  }));

  it('表示中にもう一度呼ぶと、表示時間が延びる', fakeAsync(() => {
    const service = new ToastService();
    service.show('1回目');
    tick(1500);
    service.show('2回目');
    tick(1500);
    expect(service.message).toBe('2回目');
    expect(service.visible).toBeTrue();
    tick(500);
    expect(service.visible).toBeFalse();
  }));
});
