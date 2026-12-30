import { A11yModule } from '@angular/cdk/a11y';
import { CommonModule } from '@angular/common';
import { Component, HostListener, OnInit } from '@angular/core';
import { CirclePlay, Ellipsis, LucideAngularModule, Plus } from 'lucide-angular';
import { ExternalLinkPrompt, ExternalLinkService } from '../../../core/services/external-link.service';
import { ConfirmModalComponent } from '../../../shared/ui/modal/confirm-modal/confirm-modal.component';
import { VideoPlaylist, VideoPlaylistInput } from '../../table-tennis/models/models';
import { AppStateService } from '../../table-tennis/services/app-state.service';
import { PlaylistFormModalComponent } from '../components/playlist-form-modal/playlist-form-modal.component';

/** 大会ごとの YouTube の再生リストを並べるページ。 */
@Component({
  selector: 'app-videos-page',
  standalone: true,
  imports: [CommonModule, A11yModule, LucideAngularModule, ConfirmModalComponent, PlaylistFormModalComponent],
  templateUrl: './videos-page.component.html',
  styleUrl: './videos-page.component.css',
})
export class VideosPageComponent implements OnInit {
  readonly PlayIcon = CirclePlay;
  readonly MenuIcon = Ellipsis;
  readonly PlusIcon = Plus;

  playlists: VideoPlaylist[] = [];
  loading = true;
  loadError = '';
  openMenuId: number | null = null;
  formOpen = false;
  editing: VideoPlaylist | null = null;
  saving = false;
  formError = '';
  pendingDelete: VideoPlaylist | null = null;
  deleting = false;
  deleteError = '';

  constructor(private readonly appState: AppStateService, readonly externalLink: ExternalLinkService) {}

  async ngOnInit(): Promise<void> {
    await this.load();
  }

  @HostListener('document:click')
  @HostListener('document:keydown.escape')
  closeMenu(): void {
    this.openMenuId = null;
  }

  toggleMenu(event: Event, playlist: VideoPlaylist): void {
    // document まで届くと、開いた直後に閉じてしまう
    event.stopPropagation();
    this.openMenuId = this.openMenuId === playlist.id ? null : playlist.id;
  }

  linkPrompt(playlist: VideoPlaylist): ExternalLinkPrompt {
    return { title: 'YouTubeを開く？', message: playlist.title };
  }

  openForm(playlist: VideoPlaylist | null): void {
    this.editing = playlist;
    this.formError = '';
    this.formOpen = true;
  }

  closeForm(): void {
    if (!this.saving) this.formOpen = false;
  }

  async save(input: VideoPlaylistInput): Promise<void> {
    if (this.saving) return;
    this.saving = true;
    this.formError = '';
    try {
      await this.appState.saveVideoPlaylist(input, this.editing?.id);
      this.formOpen = false;
      await this.load();
    } catch (error) {
      this.formError = this.saveErrorMessage(error);
    } finally {
      this.saving = false;
    }
  }

  askDelete(playlist: VideoPlaylist): void {
    this.deleteError = '';
    this.pendingDelete = playlist;
  }

  async confirmDelete(playlist: VideoPlaylist): Promise<void> {
    if (this.deleting) return;
    this.deleting = true;
    try {
      await this.appState.deleteVideoPlaylist(playlist.id);
      this.pendingDelete = null;
      await this.load();
    } catch {
      this.deleteError = '削除できませんでした。時間をおいて再度お試しください。';
    } finally {
      this.deleting = false;
    }
  }

  private async load(): Promise<void> {
    this.loadError = '';
    try {
      this.playlists = await this.appState.loadVideoPlaylists();
    } catch {
      this.loadError = '大会動画の一覧を読み込めませんでした。時間をおいて再度お試しください。';
    } finally {
      this.loading = false;
    }
  }

  private saveErrorMessage(error: unknown): string {
    const detail = error instanceof Error ? error.message : '';
    if (detail.includes('only YouTube playlist URLs')) return 'YouTubeの再生リストのURLを入力してください。';
    if (detail.includes('already exists')) return 'この再生リストはすでに登録されています。';
    if (detail.includes('is not available')) return '再生リストが見つかりません。YouTubeで「限定公開」か「公開」になっているか確認してください。';
    if (detail.includes('failed to fetch playlist info')) return 'YouTubeから情報を取得できませんでした。時間をおいて再度お試しください。';
    return '保存できませんでした。時間をおいて再度お試しください。';
  }
}
