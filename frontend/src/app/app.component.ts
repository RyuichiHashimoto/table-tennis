import { CommonModule } from '@angular/common';
import { Component, OnInit } from '@angular/core';
import { RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { ChartNoAxesColumn, ClipboardList, LucideAngularModule } from 'lucide-angular';
import { ThemeService } from './core/services/theme.service';

@Component({
  selector: 'app-root',
  standalone: true,
  imports: [
    CommonModule,
    RouterOutlet,
    RouterLink,
    RouterLinkActive,
    LucideAngularModule,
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
