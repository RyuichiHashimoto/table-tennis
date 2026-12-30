import { A11yModule } from '@angular/cdk/a11y';
import { CommonModule } from '@angular/common';
import { Component, EventEmitter, HostListener, Input, OnInit, Output } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ModalComponent } from '../../../../shared/ui/modal/modal/modal.component';
import { VideoPlaylist, VideoPlaylistInput } from '../../../table-tennis/models/models';

/** 再生リストの追加と編集の入力欄。開くときに作り、閉じるときに破棄する前提。 */
@Component({
  selector: 'app-playlist-form-modal',
  standalone: true,
  imports: [CommonModule, FormsModule, A11yModule, ModalComponent],
  templateUrl: './playlist-form-modal.component.html',
  styleUrl: './playlist-form-modal.component.css',
})
export class PlaylistFormModalComponent implements OnInit {
  /** 編集する再生リスト。追加のときは null */
  @Input() playlist: VideoPlaylist | null = null;
  @Input() saving = false;
  @Input() errorMessage = '';

  @Output() saved = new EventEmitter<VideoPlaylistInput>();
  @Output() cancelled = new EventEmitter<void>();

  url = '';
  title = '';
  heldOn = '';

  ngOnInit(): void {
    this.url = this.playlist?.url ?? '';
    this.title = this.playlist?.title ?? '';
    this.heldOn = this.playlist?.heldOn ?? '';
  }

  @HostListener('document:keydown.escape')
  cancel(): void {
    this.cancelled.emit();
  }

  get canSave(): boolean {
    return !!this.url.trim();
  }

  get submitLabel(): string {
    if (this.saving) return '保存中…';
    return this.playlist ? '変更する' : '追加する';
  }

  submit(): void {
    // 保存中にボタンを無効にするとフォーカスが外れるため、二重の送信はここで止める
    if (this.saving || !this.canSave) return;
    this.saved.emit({ url: this.url.trim(), title: this.title.trim() || undefined, heldOn: this.heldOn || undefined });
  }
}
