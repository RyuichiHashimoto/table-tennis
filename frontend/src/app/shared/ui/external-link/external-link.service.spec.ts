import { ExternalLinkService } from './external-link.service';

describe('ExternalLinkService', () => {
  let service: ExternalLinkService;
  let open: jasmine.Spy;

  beforeEach(() => {
    service = new ExternalLinkService();
    open = spyOn(window, 'open');
  });

  it('確認してから開く', () => {
    service.request('https://example.com/a');
    expect(service.pending?.message).toBe('外部サイト（example.com）を開きますか？');
    expect(open).not.toHaveBeenCalled();
    service.confirm();
    expect(open).toHaveBeenCalledOnceWith('https://example.com/a', '_blank', 'noopener,noreferrer');
    expect(service.pending).toBeNull();
  });

  it('名前を渡すと、その名前で確認する', () => {
    service.request('https://www.google.com/maps/search/', 'Googleマップ');
    expect(service.pending?.message).toBe('Googleマップを開きますか？');
  });

  it('キャンセルしたら開かない', () => {
    service.request('https://example.com/a');
    service.cancel();
    service.confirm();
    expect(open).not.toHaveBeenCalled();
  });

  it('http(s) 以外は受け付けない', () => {
    service.request('javascript:alert(1)');
    expect(service.pending).toBeNull();
  });
});
