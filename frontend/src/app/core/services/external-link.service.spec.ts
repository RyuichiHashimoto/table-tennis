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
    expect(service.pending?.message).toBe('example.com\nこのサイトを開きますか？');
    expect(open).not.toHaveBeenCalled();
    service.confirm();
    expect(open).toHaveBeenCalledOnceWith('https://example.com/a', '_blank', 'noopener,noreferrer');
    expect(service.pending).toBeNull();
  });

  it('タイトルと本文を渡すと、その内容で確認する', () => {
    service.request('https://www.google.com/maps/search/', { title: 'Googleマップを開く？', message: '春季大会\n市民体育館' });
    expect(service.pending?.title).toBe('Googleマップを開く？');
    expect(service.pending?.message).toBe('春季大会\n市民体育館');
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
