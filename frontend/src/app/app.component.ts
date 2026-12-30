import { CommonModule } from '@angular/common';
import { Component, OnInit } from '@angular/core';
import { RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { ChartNoAxesColumn, ClipboardList, LucideAngularModule } from 'lucide-angular';
import { NavigationMenuComponent } from './core/components/navigation-menu/navigation-menu.component';
import { ThemeService } from './core/services/theme.service';
import { ExternalLinkConfirmComponent } from './shared/ui/external-link/external-link-confirm/external-link-confirm.component';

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
    ExternalLinkConfirmComponent,
  ],
  templateUrl: './app.component.html',
  styleUrl: './app.component.css',
})
export class AppComponent implements OnInit {
  readonly MatchIcon = ClipboardList;
  readonly DashboardIcon = ChartNoAxesColumn;

  constructor(private readonly themeService: ThemeService) {}

  ngOnInit(): void {
    this.themeService.init();
  }
}
