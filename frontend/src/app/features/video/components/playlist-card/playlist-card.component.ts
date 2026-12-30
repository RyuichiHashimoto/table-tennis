import { CommonModule } from '@angular/common';
import { Component, ElementRef, EventEmitter, HostListener, Input, OnChanges, Output, SimpleChanges } from '@angular/core';
import { ArrowUpRight, ChevronDown, CirclePlay, Ellipsis, LucideAngularModule } from 'lucide-angular';
import { ExternalLinkService } from '../../../../core/services/external-link.service';
import { PlaylistVideo, VideoPlaylist } from '../../../table-tennis/models/models';
import { hasVersus } from '../../playlist-search';

const SECONDS_PER_MINUTE = 60;
const LINK_TITLE = 'YouTubeを開く？';

/** 大会1件のカード。押すと、入っている動画の一覧を開く。 */
@Component({
  selector: 'app-playlist-card',
  standalone: true,
  imports: [CommonModule, LucideAngularModule],
  templateUrl: './playlist-card.component.html',
  styleUrl: './playlist-card.component.css',
})
export class PlaylistCardComponent implements OnChanges {
  @Input({ required: true }) playlist!: VideoPlaylist;
  /** 一覧に出す動画。検索中は、一致したものだけ */
  @Input() videos: PlaylistVideo[] = [];
  @Input() filtered = false;
  @Input() refreshing = false;

  @Output() refreshRequested = new EventEmitter<void>();
  @Output() editRequested = new EventEmitter<void>();
  @Output() deleteRequested = new EventEmitter<void>();

  readonly PlayIcon = CirclePlay;
  readonly MenuIcon = Ellipsis;
  readonly ExternalIcon = ArrowUpRight;
  readonly ChevronIcon = ChevronDown;
  readonly hasVersus = hasVersus;
  readonly linkTitle = LINK_TITLE;

  expanded = false;
  menuOpen = false;
  hasUnseparated = false;

  constructor(readonly externalLink: ExternalLinkService, private readonly element: ElementRef<HTMLElement>) {}

  ngOnChanges(changes: SimpleChanges): void {
    if (changes['playlist']) {
      this.hasUnseparated = (this.playlist.videos ?? []).some((video) => !hasVersus(video.title));
    }
    // 動画が絞り込まれたら結果を見せ、検索をやめたら閉じる
    if (changes['filtered']) this.expanded = this.filtered;
  }

  @HostListener('document:click', ['$event'])
  onDocumentClick(event: MouseEvent): void {
    const menu = this.element.nativeElement.querySelector('.playlist-menu');
    if (!menu?.contains(event.target as Node)) this.menuOpen = false;
  }

  @HostListener('document:keydown.escape')
  closeMenu(): void {
    this.menuOpen = false;
  }

  openPlaylist(event: MouseEvent): void {
    this.externalLink.onLinkClick(event, { title: LINK_TITLE, message: this.playlist.title });
    this.menuOpen = false;
  }

  choose(action: EventEmitter<void>): void {
    this.menuOpen = false;
    action.emit();
  }

  get countLabel(): string {
    const total = this.playlist.videos?.length;
    if (total === undefined) return '動画は未取得';
    return this.filtered ? `${total}本中${this.videos.length}本` : `${total}本`;
  }

  videoUrl(video: PlaylistVideo): string {
    return `https://www.youtube.com/watch?v=${encodeURIComponent(video.videoId)}`;
  }

  durationLabel(seconds: number): string {
    const minutes = Math.floor(seconds / SECONDS_PER_MINUTE);
    return `${minutes}:${String(seconds % SECONDS_PER_MINUTE).padStart(2, '0')}`;
  }
}
