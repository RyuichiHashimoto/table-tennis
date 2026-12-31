import { CommonModule } from '@angular/common';
import {
  AfterViewInit,
  Component,
  ElementRef,
  EventEmitter,
  Input,
  NgZone,
  OnChanges,
  OnDestroy,
  Output,
  ViewChild,
} from '@angular/core';
import { loadGoogleMaps } from '../../../../core/services/google-maps-loader';
import { ThemeService } from '../../../../core/services/theme.service';
import { VenuePin } from './venue-pins';

/** 大会が無いときに出す場所（大阪と京都の間） */
const DEFAULT_CENTER = { lat: 34.85, lng: 135.6 };
const DEFAULT_ZOOM = 10;
/** ピンが1本でも、周りの地名や駅が見える大きさにとどめる */
const MAX_FIT_ZOOM = 14;
const FIT_PADDING_PX = 36;
/** ピンの形。先端を (0, 0) に置く */
const PIN_PATH = 'M0 0C-3-7-12-13-12-22a12 12 0 1 1 24 0C12-13 3-7 0 0Z';
const PIN_LABEL_Y = -22;
const PIN_COLOR = '#008f58';
const SELECTED_PIN_COLOR = '#d44848';

/** 会場ごとのピンを Google マップに出す。ピンの中の数字は大会の件数。 */
@Component({
  selector: 'app-schedule-map',
  standalone: true,
  imports: [CommonModule],
  templateUrl: './schedule-map.component.html',
  styleUrl: './schedule-map.component.css',
})
export class ScheduleMapComponent implements AfterViewInit, OnChanges, OnDestroy {
  @Input() pins: readonly VenuePin[] = [];
  @Input() selectedKey: string | null = null;
  /** 地図を画面に出していれば true。隠れている間は大きさが無いので、表示範囲を合わせない */
  @Input() active = true;
  @Output() selectedKeyChange = new EventEmitter<string>();

  @ViewChild('canvas', { static: true }) private canvas!: ElementRef<HTMLDivElement>;

  ready = false;
  error = '';
  canRetry = false;

  private map: google.maps.Map | null = null;
  private readonly markers = new Map<string, google.maps.Marker>();
  private destroyed = false;
  /** 今のピンに表示範囲を合わせ終えていれば true */
  private fitted = false;
  private drawnPins = '';
  private drawnSelection: string | null = null;

  constructor(
    private readonly zone: NgZone,
    private readonly theme: ThemeService,
  ) {}

  ngAfterViewInit(): void { void this.start(); }

  ngOnChanges(): void { this.draw(); }

  ngOnDestroy(): void {
    this.destroyed = true;
    this.clearMarkers();
  }

  async start(): Promise<void> {
    this.error = '';
    try {
      await loadGoogleMaps(() => this.zone.run(() => this.fail('Google マップを利用できません。キーの設定を確認してください。', false)));
      await Promise.all([google.maps.importLibrary('maps'), google.maps.importLibrary('marker')]);
      if (this.destroyed) return;
      // 地図の上でマウスを動かすたびに、画面全体を更新しないようにする
      this.zone.runOutsideAngular(() => {
        this.map = new google.maps.Map(this.canvas.nativeElement, {
          center: DEFAULT_CENTER,
          zoom: DEFAULT_ZOOM,
          colorScheme: this.theme.getTheme() === 'dark' ? 'DARK' : 'LIGHT',
          clickableIcons: false,
          gestureHandling: 'greedy',
          mapTypeControl: false,
          streetViewControl: false,
        });
      });
      this.ready = true;
      this.draw();
    } catch {
      this.fail('地図を読み込めませんでした。通信状態を確認してください。', true);
    }
  }

  private fail(message: string, canRetry: boolean): void {
    this.error = message;
    this.canRetry = canRetry;
  }

  /** 画面の更新のたびに呼ばれるので、変わったところだけを描き直す。 */
  private draw(): void {
    if (!this.map) return;
    const signature = JSON.stringify(this.pins.map((pin) => [pin.key, pin.label, pin.matches.length]));
    if (signature !== this.drawnPins) {
      this.drawnPins = signature;
      this.drawnSelection = this.selectedKey;
      this.fitted = false;
      this.drawMarkers(this.map);
    } else if (this.selectedKey !== this.drawnSelection) {
      const previous = this.drawnSelection;
      this.drawnSelection = this.selectedKey;
      for (const key of [previous, this.selectedKey]) this.paint(key);
    }
    if (this.active && !this.fitted) {
      this.fitted = true;
      // 隠していた地図は、大きさが決まってから合わせる
      this.zone.runOutsideAngular(() => requestAnimationFrame(() => this.fit()));
    }
  }

  private drawMarkers(map: google.maps.Map): void {
    this.clearMarkers();
    for (const pin of this.pins) {
      const marker = this.zone.runOutsideAngular(() => new google.maps.Marker({
        map,
        position: pin.position,
        title: `${pin.label}（${pin.matches.length}件）`,
        label: { text: String(pin.matches.length), color: '#ffffff', fontSize: '13px', fontWeight: '700' },
      }));
      marker.addListener('click', () => this.zone.run(() => this.selectedKeyChange.emit(pin.key)));
      this.markers.set(pin.key, marker);
      this.paint(pin.key);
    }
  }

  private paint(key: string | null): void {
    const marker = key === null ? undefined : this.markers.get(key);
    if (!marker) return;
    const selected = key === this.drawnSelection;
    marker.setIcon({
      path: PIN_PATH,
      fillColor: selected ? SELECTED_PIN_COLOR : PIN_COLOR,
      fillOpacity: 1,
      strokeColor: '#ffffff',
      strokeWeight: 1.5,
      scale: selected ? 1.25 : 1,
      labelOrigin: new google.maps.Point(0, PIN_LABEL_Y),
    });
    marker.setZIndex(selected ? 1 : 0);
  }

  private fit(): void {
    if (!this.map || !this.pins.length) return;
    const bounds = new google.maps.LatLngBounds();
    for (const pin of this.pins) bounds.extend(pin.position);
    // 合わせている間だけ拡大の上限をかけ、そのあとは自由に拡大できるようにする
    const map = this.map;
    map.setOptions({ maxZoom: MAX_FIT_ZOOM });
    google.maps.event.addListenerOnce(map, 'idle', () => map.setOptions({ maxZoom: null }));
    map.fitBounds(bounds, FIT_PADDING_PX);
  }

  private clearMarkers(): void {
    for (const marker of this.markers.values()) {
      google.maps.event.clearInstanceListeners(marker);
      marker.setMap(null);
    }
    this.markers.clear();
  }
}
