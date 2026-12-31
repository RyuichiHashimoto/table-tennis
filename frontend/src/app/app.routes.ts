import { Routes } from '@angular/router';
import { runtimeConfig } from './core/config/runtime-config';
import { AnalysisPageComponent } from './features/analysis/pages/analysis-page.component';
import { PrivacyPageComponent } from './features/legal/pages/privacy-page/privacy-page.component';
import { TermsPageComponent } from './features/legal/pages/terms-page/terms-page.component';
import { MatchInputPageComponent } from './features/match/pages/match-input-page/match-input-page.component';
import { MatchesListPageComponent } from './features/match-list/pages/matches-list-page.component';
import { MatchSummaryPageComponent } from './features/match/pages/match-summary-page/match-summary-page.component';
import { DisplaySettingsPageComponent } from './features/settings/pages/display-settings-page/display-settings-page.component';
import { SettingsPageComponent } from './features/settings/pages/settings-page/settings-page.component';
import { TagDefinitionsPageComponent } from './features/settings/pages/tag-definitions-page/tag-definitions-page.component';
import { UiPreviewPageComponent } from './features/settings/pages/ui-preview-page/ui-preview-page.component';
import { SchedulePageComponent } from './features/schedule/pages/schedule-page.component';
import { TournamentSettingsPageComponent } from './features/settings/pages/tournament-settings-page/tournament-settings-page.component';
import { MobileMatchPreviewPageComponent } from './features/match/pages/mobile-match-preview-page/mobile-match-preview-page.component';
import { VideosPageComponent } from './features/video/pages/videos-page.component';
import { DashboardPageComponent } from './features/dashboard/pages/dashboard-page.component';

const DEVELOPER_PATH = 'developer';
const DEVELOPER_ALIAS_PATHS = ['debug', 'settings/ui-preview', 'settings/debugs'];

/** 開発者向けの画面。公開用では、URL を直接開いても日程画面へ移す。 */
const developerRoutes: Routes = runtimeConfig.isPublic
  ? redirectAll([DEVELOPER_PATH, ...DEVELOPER_ALIAS_PATHS], 'schedule')
  : [{ path: DEVELOPER_PATH, component: UiPreviewPageComponent }, ...redirectAll(DEVELOPER_ALIAS_PATHS, DEVELOPER_PATH)];

function redirectAll(paths: string[], redirectTo: string): Routes {
  return paths.map((path) => ({ path, pathMatch: 'full', redirectTo }));
}

export const appRoutes: Routes = [
  { path: '', pathMatch: 'full', redirectTo: 'schedule' },
  { path: 'matches', component: MatchesListPageComponent },
  { path: 'tournament-videos', component: VideosPageComponent },
  { path: 'schedule', component: SchedulePageComponent },
  { path: 'dashboard', component: DashboardPageComponent },
  { path: 'analysis', component: AnalysisPageComponent },
  ...developerRoutes,
  {
    path: 'settings',
    component: SettingsPageComponent,
    children: [
      { path: '', pathMatch: 'full', redirectTo: 'tags' },
      { path: 'tags', component: TagDefinitionsPageComponent },
      { path: 'tournaments', component: TournamentSettingsPageComponent },
      { path: 'display', component: DisplaySettingsPageComponent },
    ],
  },
  { path: 'terms', component: TermsPageComponent },
  { path: 'privacy', component: PrivacyPageComponent },
  { path: 'match/:uuid/summary', component: MatchSummaryPageComponent },
  { path: 'match/:uuid/edit', component: MatchInputPageComponent },
  { path: 'match/:uuid/mobile-preview', component: MobileMatchPreviewPageComponent },
  { path: '**', redirectTo: 'matches' },
];
