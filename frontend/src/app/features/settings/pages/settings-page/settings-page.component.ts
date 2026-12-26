import { CommonModule } from '@angular/common';
import { Component } from '@angular/core';
import { NavigationEnd, Router, RouterModule } from '@angular/router';
import { filter } from 'rxjs/operators';

type SettingsSection = {
  id: 'tags' | 'tournaments' | 'display';
  path: string;
  title: string;
};

@Component({
  selector: 'app-settings-page',
  standalone: true,
  imports: [CommonModule, RouterModule],
  templateUrl: './settings-page.component.html',
  styleUrl: './settings-page.component.css',
})
export class SettingsPageComponent {
  readonly sections: SettingsSection[] = [
    {
      id: 'tags',
      path: '/settings/tags',
      title: 'タグ設定',
    },
    {
      id: 'tournaments',
      path: '/settings/tournaments',
      title: '大会日程設定',
    },
    {
      id: 'display',
      path: '/settings/display',
      title: '表示設定',
    },
  ];

  selectedSection = this.sections[0];

  constructor(private readonly router: Router) {
    this.syncSectionFromUrl(this.router.url);
    this.router.events
      .pipe(filter((event): event is NavigationEnd => event instanceof NavigationEnd))
      .subscribe((event) => this.syncSectionFromUrl(event.urlAfterRedirects));
  }

  private syncSectionFromUrl(url: string): void {
    this.selectedSection = this.sections.find((section) => url.startsWith(section.path)) ?? this.sections[0];
  }
}
