import { CommonModule } from '@angular/common';
import { Component, OnDestroy, OnInit } from '@angular/core';
import { runtimeConfig } from '../../../../core/config/runtime-config';
import { FormsModule } from '@angular/forms';
import { Download, LucideAngularModule } from 'lucide-angular';
import { ExternalLinkService } from '../../../../core/services/external-link.service';
import { AddIconComponent } from '../../../../shared/ui/icon-button/add-icon/add-icon.component';
import { DeleteIconComponent } from '../../../../shared/ui/icon-button/delete-icon/delete-icon.component';
import { EditIconComponent } from '../../../../shared/ui/icon-button/edit-icon/edit-icon.component';
import { ConfirmModalComponent } from '../../../../shared/ui/modal/confirm-modal/confirm-modal.component';
import { StandardTableComponent } from '../../../../shared/ui/table/standard-table/standard-table.component';
import { SiteAccordionComponent } from './components/site-accordion/site-accordion.component';
import { ReferenceSite, fetchResultDetail, fetchStatus, fetchStatusClass, isUnfetched, lastFetchedLabel } from './reference-site';

/** 取得中のサイトの状態を確認する間隔 */
const FETCH_POLL_INTERVAL_MS = 3000;
const SECONDS_PER_MINUTE = 60;

interface SiteForm {
  name: string;
  url: string;
  region: string;
  enabled: boolean;
  memo: string;
}

@Component({
  selector: 'app-tournament-settings-page',
  standalone: true,
  imports: [CommonModule, FormsModule, LucideAngularModule, AddIconComponent, EditIconComponent, DeleteIconComponent, ConfirmModalComponent, StandardTableComponent, SiteAccordionComponent],
  templateUrl: './tournament-settings-page.component.html',
  styleUrl: './tournament-settings-page.component.css',
})
export class TournamentSettingsPageComponent implements OnInit, OnDestroy {
  /** 公開用では収集元を固定しているため、変更の操作を出さない（API も 403 で断る） */
  readonly editable = !runtimeConfig.isPublic;
  readonly emptySitesMessage = this.editable
    ? '収集元サイトがありません。「追加」から登録してください。'
    : '収集元サイトがありません。';
  readonly status = fetchStatus;
  readonly statusClass = fetchStatusClass;
  readonly statusTitle = fetchResultDetail;
  readonly lastFetched = lastFetchedLabel;
  readonly DownloadIcon = Download;

  sites: ReferenceSite[] = [];
  loading = false;
  loadError = '';
  fetchError = '';
  editingId?: number;
  pendingDelete?: ReferenceSite;
  modalOpen = false;
  saving = false;
  formError = '';
  deleteError = '';
  form: SiteForm = this.emptyForm();
  private pollTimer?: ReturnType<typeof setTimeout>;
  private destroyed = false;

  constructor(readonly externalLink: ExternalLinkService) {}

  /** 操作の列に出すボタンがあるか */
  get hasActions(): boolean {
    return this.editable || this.sites.some((site) => this.canShowFetch(site));
  }

  canShowFetch(site: ReferenceSite): boolean {
    return isUnfetched(site) && (this.editable || site.enabled);
  }

  async ngOnInit(): Promise<void> {
    await this.loadSites();
  }

  ngOnDestroy(): void {
    this.destroyed = true;
    clearTimeout(this.pollTimer);
  }

  openCreate(): void {
    this.editingId = undefined;
    this.form = this.emptyForm();
    this.formError = '';
    this.modalOpen = true;
  }

  openEdit(site: ReferenceSite): void {
    this.editingId = site.id;
    this.form = { name: site.name, url: site.url, region: site.region, enabled: site.enabled, memo: site.memo };
    this.formError = '';
    this.modalOpen = true;
  }

  closeModal(): void {
    this.modalOpen = false;
  }

  async saveSite(): Promise<void> {
    if (!this.form.name.trim() || !this.form.url.trim() || this.saving) return;
    const body: SiteForm = { ...this.form, name: this.form.name.trim(), url: this.form.url.trim(), region: this.form.region.trim() };
    this.saving = true;
    this.formError = '';
    try {
      if (this.editingId === undefined) {
        await this.request<ReferenceSite>('/schedule/sources', { method: 'POST', body: JSON.stringify(body) });
      } else {
        await this.request<ReferenceSite>(`/schedule/sources/${this.editingId}`, { method: 'PATCH', body: JSON.stringify(body) });
      }
      this.closeModal();
      await this.loadSites();
    } catch (error) {
      this.formError = this.errorMessage(error);
    } finally {
      this.saving = false;
    }
  }

  async toggleEnabled(site: ReferenceSite): Promise<void> {
    try {
      const updated = await this.request<ReferenceSite>(`/schedule/sources/${site.id}`, {
        method: 'PATCH',
        body: JSON.stringify({ enabled: !site.enabled }),
      });
      this.replaceSite(updated);
    } catch (error) {
      this.loadError = this.errorMessage(error);
    }
  }

  /** 未取得のサイトの取得を始める。取得は backend で続くため、終わるまで状態を確認する。 */
  async fetchSite(site: ReferenceSite): Promise<void> {
    if (site.fetching) return;
    this.fetchError = '';
    this.replaceSite({ ...site, fetching: true });
    try {
      this.replaceSite(await this.request<ReferenceSite>(`/schedule/sources/${site.id}/fetch`, { method: 'POST' }));
      this.schedulePoll();
    } catch (error) {
      this.fetchError = `「${site.name}」: ${this.errorMessage(error)}`;
      this.replaceSite({ ...site, fetching: false });
      // 定期実行などで取得済みになっていることがあるため、最新の状態を読み直す
      await this.loadSites();
    }
  }

  async confirmDelete(): Promise<void> {
    if (!this.pendingDelete) return;
    try {
      await this.request<{ ok: boolean }>(`/schedule/sources/${this.pendingDelete.id}`, { method: 'DELETE' });
      this.pendingDelete = undefined;
      this.deleteError = '';
      await this.loadSites();
    } catch (error) {
      this.deleteError = this.errorMessage(error);
    }
  }

  cancelDelete(): void {
    this.pendingDelete = undefined;
    this.deleteError = '';
  }

  private async loadSites(): Promise<void> {
    this.loading = true;
    this.loadError = '';
    try {
      this.sites = await this.request<ReferenceSite[]>('/schedule/sources');
      this.schedulePoll();
    } catch (error) {
      this.loadError = this.errorMessage(error);
    } finally {
      this.loading = false;
    }
  }

  private replaceSite(updated: ReferenceSite): void {
    this.sites = this.sites.map((item) => item.id === updated.id ? updated : item);
  }

  /** 取得中のサイトがある間だけ、一定の間隔で一覧を読み直す。 */
  private schedulePoll(): void {
    clearTimeout(this.pollTimer);
    if (this.destroyed || !this.sites.some((site) => site.fetching)) return;
    this.pollTimer = setTimeout(() => void this.pollSites(), FETCH_POLL_INTERVAL_MS);
  }

  private async pollSites(): Promise<void> {
    const fetchingIds = new Set(this.sites.filter((site) => site.fetching).map((site) => site.id));
    try {
      this.sites = await this.request<ReferenceSite[]>('/schedule/sources');
      this.loadError = '';
      const unfinished = this.sites.find((site) => fetchingIds.has(site.id) && !site.fetching && isUnfetched(site));
      if (unfinished) {
        this.fetchError = `「${unfinished.name}」の取得を完了できませんでした。時間をおいて再度お試しください。`;
      }
    } catch (error) {
      this.loadError = this.errorMessage(error);
    }
    this.schedulePoll();
  }

  private async request<T>(path: string, init: RequestInit = {}): Promise<T> {
    const response = await fetch(`${runtimeConfig.apiBase}${path}`, {
      ...init,
      headers: { 'Content-Type': 'application/json', ...(init.headers ?? {}) },
    });
    if (!response.ok) {
      const body = await response.json().catch(() => ({}));
      throw new Error(this.detailMessage(body.detail) || `API error (${response.status})`);
    }
    return response.json() as Promise<T>;
  }

  private detailMessage(detail: unknown): string {
    if (typeof detail === 'string') {
      return detail.includes('same URL') ? '同じURLの収集元サイトがすでに登録されています。' : detail;
    }
    if (Array.isArray(detail)) {
      return detail.some((item) => String(item?.loc?.at(-1)) === 'url')
        ? 'URLは http:// または https:// で始まる形式で入力してください。'
        : '入力内容を確認してください。';
    }
    return this.fetchRejectionMessage(detail as { code?: string; retry_after_sec?: number } | undefined);
  }

  /** データ読み込みを断られた理由。それ以外なら空文字。 */
  private fetchRejectionMessage(detail?: { code?: string; retry_after_sec?: number }): string {
    switch (detail?.code) {
      case 'rate_limited':
        return `連続した読み込みは制限しています。${this.waitLabel(detail.retry_after_sec ?? 0)}後に再度お試しください。`;
      case 'busy':
        return '別の収集を実行中です。終わってから再度お試しください。';
      case 'already_fetched':
        return 'すでに取得済みです。';
      case 'disabled':
        return '収集が無効のため読み込めません。';
      default:
        return '';
    }
  }

  private waitLabel(seconds: number): string {
    return seconds > SECONDS_PER_MINUTE ? `約${Math.ceil(seconds / SECONDS_PER_MINUTE)}分` : `約${seconds}秒`;
  }

  private errorMessage(error: unknown): string {
    return error instanceof Error ? error.message : '通信に失敗しました。';
  }

  private emptyForm(): SiteForm {
    return { name: '', url: '', region: '', enabled: true, memo: '' };
  }
}
