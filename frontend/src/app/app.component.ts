import { A11yModule } from '@angular/cdk/a11y';
import { CommonModule } from '@angular/common';
import { Component, OnInit } from '@angular/core';
import { RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { ChartNoAxesColumn, CirclePlay, ClipboardList, ExternalLink, LucideAngularModule } from 'lucide-angular';
import { NavigationMenuComponent } from './core/components/navigation-menu/navigation-menu.component';
import { ExternalLinkService } from './core/services/external-link.service';
import { ThemeService } from './core/services/theme.service';
import { ModalComponent } from './shared/ui/modal/modal/modal.component';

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
    ModalComponent,
  ],
  templateUrl: './app.component.html',
  styleUrl: './app.component.css',
})
export class AppComponent implements OnInit {
  readonly MatchIcon = ClipboardList;
  readonly VideoIcon = CirclePlay;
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
