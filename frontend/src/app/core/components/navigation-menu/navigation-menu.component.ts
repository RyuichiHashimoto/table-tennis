import { CommonModule } from '@angular/common';
import { Component, ElementRef, HostListener, ViewChild } from '@angular/core';
import { RouterLink, RouterLinkActive } from '@angular/router';
import { LucideAngularModule, Menu, X } from 'lucide-angular';
import { runtimeConfig } from '../../config/runtime-config';

type NavigationMenuItem = {
  path: string;
  label: string;
};

@Component({
  selector: 'app-navigation-menu',
  standalone: true,
  imports: [CommonModule, RouterLink, RouterLinkActive, LucideAngularModule],
  templateUrl: './navigation-menu.component.html',
  styleUrl: './navigation-menu.component.css',
})
export class NavigationMenuComponent {
  readonly MenuIcon = Menu;
  readonly CloseIcon = X;
  readonly items: NavigationMenuItem[] = [
    { path: '/settings/tags', label: 'タグ設定' },
    { path: '/settings/tournaments', label: '大会日程設定' },
    { path: '/settings/display', label: '表示設定' },
    { path: '/terms', label: '利用規約' },
    { path: '/privacy', label: 'プライバシーポリシー' },
    ...(runtimeConfig.isPublic ? [] : [{ path: '/developer', label: 'デバッグ' }]),
  ];

  isOpen = false;

  @ViewChild('toggleButton') private toggleButton?: ElementRef<HTMLButtonElement>;

  toggle(): void {
    this.isOpen = !this.isOpen;
  }

  close(): void {
    this.isOpen = false;
  }

  @HostListener('document:keydown.escape')
  closeByEscape(): void {
    if (!this.isOpen) return;
    this.close();
    // 閉じた後もキーボード操作を続けられるよう、開閉ボタンにフォーカスを戻す
    this.toggleButton?.nativeElement.focus();
  }

  trackByPath(_index: number, item: NavigationMenuItem): string {
    return item.path;
  }
}
