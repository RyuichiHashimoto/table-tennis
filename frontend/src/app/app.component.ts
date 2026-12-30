import { A11yModule } from '@angular/cdk/a11y';
import { CommonModule } from '@angular/common';
import { Component, OnInit } from '@angular/core';
import { RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { ChartNoAxesColumn, ClipboardList, ExternalLink, LucideAngularModule } from 'lucide-angular';
import { NavigationMenuComponent } from './core/components/navigation-menu/navigation-menu.component';
import { ExternalLinkService } from './core/services/external-link.service';
import { ThemeService } from './core/services/theme.service';
import { ConfirmModalComponent } from './shared/ui/modal/confirm-modal/confirm-modal.component';

@Component({
  selector: 'app-root',
  standalone: true,
  imports: [
    CommonModule,
    RouterOutlet,
    RouterLink,
    RouterLinkActive,
    LucideAngularModule,
    NavigationMenuComponent,
    A11yModule,
    ConfirmModalComponent,
  ],
  templateUrl: './app.component.html',
  styleUrl: './app.component.css',
})
export class AppComponent implements OnInit {
  readonly MatchIcon = ClipboardList;
  readonly DashboardIcon = ChartNoAxesColumn;
  readonly ExternalLinkIcon = ExternalLink;

  constructor(
    private readonly themeService: ThemeService,
    readonly externalLink: ExternalLinkService,
  ) {}

  ngOnInit(): void {
    this.themeService.init();
  }
}
