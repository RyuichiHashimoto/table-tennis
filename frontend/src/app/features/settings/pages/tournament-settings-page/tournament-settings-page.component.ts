import { CommonModule } from '@angular/common';
import { Component, OnInit } from '@angular/core';
import { runtimeConfig } from '../../../../core/config/runtime-config';
import { FormsModule } from '@angular/forms';
import { AddIconComponent } from '../../../../shared/ui/icon-button/add-icon/add-icon.component';
import { DeleteIconComponent } from '../../../../shared/ui/icon-button/delete-icon/delete-icon.component';
import { EditIconComponent } from '../../../../shared/ui/icon-button/edit-icon/edit-icon.component';
import { ConfirmModalComponent } from '../../../../shared/ui/modal/confirm-modal/confirm-modal.component';
import { StandardTableComponent } from '../../../../shared/ui/table/standard-table/standard-table.component';

type FetchStatus = '正常' | '取得失敗' | '未取得';

/** backend の参照サイト（GET /schedule/sources の1件）。 */
interface ReferenceSite {
  id: number;
  name: string;
  url: string;
  region: string;
  enabled: boolean;
  memo: string;
  last_fetched_at: string | null;
  last_status: 'ok' | 'error' | null;
  last_error: string | null;
  last_imported: number | null;
}

interface SiteForm {
  name: string;
  url: string;
  region: string;
  enabled: boolean;
  memo: string;
}

interface DisplayConditions {
  period: string;
  showClosed: boolean;
  showUnknownDeadline: boolean;
  region: string;
  tournamentType: string;
  deduplicate: boolean;
  sortOrder: string;
}

@Component({
  selector: 'app-tournament-settings-page',
  standalone: true,
  imports: [CommonModule, FormsModule, AddIconComponent, EditIconComponent, DeleteIconComponent, ConfirmModalComponent, StandardTableComponent],
  templateUrl: './tournament-settings-page.component.html',
  styleUrl: './tournament-settings-page.component.css',
})
export class TournamentSettingsPageComponent implements OnInit {
  private readonly conditionsKey = 'tt-tournament-display-conditions';

  sites: ReferenceSite[] = [];
  conditions: DisplayConditions = this.readConditions();
  loading = false;
  loadError = '';
  editingId?: number;
  pendingDelete?: ReferenceSite;
  modalOpen = false;
  saving = false;
  formError = '';
  deleteError = '';
  form: SiteForm = this.emptyForm();

  async ngOnInit(): Promise<void> {
    await this.loadSites();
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
      this.sites = this.sites.map((item) => item.id === site.id ? updated : item);
    } catch (error) {
      this.loadError = this.errorMessage(error);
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

  saveConditions(): void {
    localStorage.setItem(this.conditionsKey, JSON.stringify(this.conditions));
  }

  status(site: ReferenceSite): FetchStatus {
    return site.last_status === 'ok' ? '正常' : site.last_status === 'error' ? '取得失敗' : '未取得';
  }

  statusClass(site: ReferenceSite): string {
    const status = this.status(site);
    return status === '正常' ? 'status-ok' : status === '取得失敗' ? 'status-error' : 'status-idle';
  }

  statusTitle(site: ReferenceSite): string {
    if (site.last_status === 'error') return site.last_error ?? '';
    if (site.last_status === 'ok') return `${site.last_imported ?? 0}件を保存`;
    return '';
  }

  lastFetched(site: ReferenceSite): string {
    if (!site.last_fetched_at) return '—';
    return new Intl.DateTimeFormat('ja-JP', { dateStyle: 'short', timeStyle: 'short' }).format(new Date(site.last_fetched_at));
  }

  private async loadSites(): Promise<void> {
    this.loading = true;
    this.loadError = '';
    try {
      this.sites = await this.request<ReferenceSite[]>('/schedule/sources');
    } catch (error) {
      this.loadError = this.errorMessage(error);
    } finally {
      this.loading = false;
    }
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
      return detail.includes('same URL') ? '同じURLの参照サイトがすでに登録されています。' : detail;
    }
    if (Array.isArray(detail)) {
      return detail.some((item) => String(item?.loc?.at(-1)) === 'url')
        ? 'URLは http:// または https:// で始まる形式で入力してください。'
        : '入力内容を確認してください。';
    }
    return '';
  }

  private errorMessage(error: unknown): string {
    return error instanceof Error ? error.message : '通信に失敗しました。';
  }

  private emptyForm(): SiteForm {
    return { name: '', url: '', region: '', enabled: true, memo: '' };
  }

  private readConditions(): DisplayConditions {
    const defaults: DisplayConditions = {
      period: '3か月', showClosed: false, showUnknownDeadline: true, region: 'すべて',
      tournamentType: 'すべて', deduplicate: true, sortOrder: '申込締切が近い順',
    };
    try { return { ...defaults, ...JSON.parse(localStorage.getItem(this.conditionsKey) ?? '{}') }; } catch { return defaults; }
  }
}
