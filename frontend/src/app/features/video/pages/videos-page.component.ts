import { A11yModule } from '@angular/cdk/a11y';
import { CommonModule } from '@angular/common';
import { Component, OnInit } from '@angular/core';
import { LucideAngularModule, Plus } from 'lucide-angular';
import { ConfirmModalComponent } from '../../../shared/ui/modal/confirm-modal/confirm-modal.component';
import { SearchFilterBarComponent } from '../../../shared/ui/search-filter-bar/search-filter-bar.component';
import { VideoPlaylist, VideoPlaylistInput } from '../../table-tennis/models/models';
import { AppStateService } from '../../table-tennis/services/app-state.service';
import { PlaylistCardComponent } from '../components/playlist-card/playlist-card.component';
import { PlaylistFormModalComponent } from '../components/playlist-form-modal/playlist-form-modal.component';
import { PlaylistSearchResult, searchPlaylists } from '../playlist-search';

/** 大会ごとの YouTube の再生リストを並べるページ。 */
@Component({
  selector: 'app-videos-page',
  standalone: true,
  imports: [CommonModule, A11yModule, LucideAngularModule, ConfirmModalComponent, SearchFilterBarComponent, PlaylistCardComponent, PlaylistFormModalComponent],
  templateUrl: './videos-page.component.html',
  styleUrl: './videos-page.component.css',
})
export class VideosPageComponent implements OnInit {
  readonly PlusIcon = Plus;

  playlists: VideoPlaylist[] = [];
  loading = true;
  loadError = '';
  refreshError = '';
  query = '';
  results: PlaylistSearchResult[] = [];
  readonly refreshingIds = new Set<number>();
  formOpen = false;
  editing: VideoPlaylist | null = null;
  saving = false;
  formError = '';
  pendingDelete: VideoPlaylist | null = null;
  deleting = false;
  deleteError = '';

  constructor(private readonly appState: AppStateService) {}

  async ngOnInit(): Promise<void> {
    await this.load();
  }

  search(query: string): void {
    this.query = query;
    this.results = searchPlaylists(this.playlists, query);
  }

  trackById(_index: number, result: PlaylistSearchResult): number {
    return result.playlist.id;
  }

  async refresh(playlist: VideoPlaylist): Promise<void> {
    if (this.refreshingIds.has(playlist.id)) return;
    this.refreshingIds.add(playlist.id);
    this.refreshError = '';
    try {
      const updated = await this.appState.refreshVideoPlaylist(playlist.id);
      this.showPlaylists(this.playlists.map((item) => (item.id === updated.id ? updated : item)));
    } catch {
      this.refreshError = `「${playlist.title}」の動画を更新できませんでした。時間をおいて再度お試しください。`;
    } finally {
      this.refreshingIds.delete(playlist.id);
    }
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
      this.showPlaylists(await this.appState.loadVideoPlaylists());
    } catch {
      this.loadError = '大会動画の一覧を読み込めませんでした。時間をおいて再度お試しください。';
    } finally {
      this.loading = false;
    }
  }

  private showPlaylists(playlists: VideoPlaylist[]): void {
    this.playlists = playlists;
    this.search(this.query);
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
