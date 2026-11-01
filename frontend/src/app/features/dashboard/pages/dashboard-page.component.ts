import { CommonModule } from '@angular/common';
import { Component, OnInit } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Match, Rally } from '../../table-tennis/models/models';
import { AppStateService } from '../../table-tennis/services/app-state.service';

interface DashboardSummary {
  pointsWon: number;
  pointsLost: number;
}

interface ReasonSummary {
  label: string;
  count: number;
  ratio: number;
}

type PeriodFilter = '3months' | '6months' | 'year' | 'all';

interface MatchResultSummary {
  match: Match;
  result: 'win' | 'loss' | 'pending';
}

interface MatchStats {
  total: number;
  winRate: number;
}

const REASON_LABELS: Readonly<Record<string, string>> = {
  own_attack_success: '自分の攻撃成功',
  serve_point: 'サーブで得点',
  receive_point: 'レシーブで得点',
  opponent_error: '相手のミス',
  own_attack_error: '自分の攻撃ミス',
  serve_error: 'サーブミス',
  receive_error: 'レシーブミス',
  opponent_attack_success: '相手の攻撃成功',
  my_miss: '自分のミス',
  op_miss: '相手のミス',
  other: 'その他',
};

@Component({
  selector: 'app-dashboard-page',
  standalone: true,
  imports: [CommonModule, FormsModule],
  templateUrl: './dashboard-page.component.html',
  styleUrl: './dashboard-page.component.css',
})
export class DashboardPageComponent implements OnInit {
  loading = true;
  loadError = '';
  summary: DashboardSummary = this.emptySummary();
  scoreReasons: ReasonSummary[] = [];
  lossReasons: ReasonSummary[] = [];
  summaryPeriod: PeriodFilter = '3months';
  matchResults: MatchResultSummary[] = [];

  constructor(private readonly state: AppStateService) {}

  async ngOnInit(): Promise<void> {
    await this.loadDashboard();
  }

  async loadDashboard(): Promise<void> {
    this.loading = true;
    this.loadError = '';
    try {
      const matches = await this.state.loadMatches();
      const ralliesByMatch = await Promise.all(matches.map((match) => this.state.loadRallies(match.uuid)));
      this.applySummary(matches, ralliesByMatch);
    } catch (error) {
      this.summary = this.emptySummary();
      this.scoreReasons = [];
      this.lossReasons = [];
      this.matchResults = [];
      this.loadError = error instanceof Error ? error.message : '集計データを読み込めませんでした。';
    } finally {
      this.loading = false;
    }
  }

  get lifetimeStats(): MatchStats {
    return this.calculateMatchStats(this.matchResults);
  }

  get periodStats(): MatchStats {
    return this.calculateMatchStats(this.filterMatchesByPeriod(this.matchResults, this.summaryPeriod));
  }

  trackReason(_index: number, reason: ReasonSummary): string {
    return reason.label;
  }

  private applySummary(matches: Match[], ralliesByMatch: Rally[][]): void {
    const rallies = ralliesByMatch.flat();
    const pointsWon = rallies.filter((rally) => rally.pointWinner === 'me').length;
    this.summary = {
      pointsWon,
      pointsLost: rallies.length - pointsWon,
    };
    this.scoreReasons = this.buildReasonSummary(rallies, 'me');
    this.lossReasons = this.buildReasonSummary(rallies, 'op');
    this.matchResults = matches.map((match, index) => ({
      match,
      result: this.resolveMatchResult(match, ralliesByMatch[index]),
    }));
  }

  private resolveMatchResult(match: Match, rallies: Rally[]): MatchResultSummary['result'] {
    const scores = new Map<number, { me: number; opponent: number }>();
    for (const rally of rallies) {
      const score = scores.get(rally.setNo) ?? { me: 0, opponent: 0 };
      if (rally.pointWinner === 'me') score.me += 1;
      else score.opponent += 1;
      scores.set(rally.setNo, score);
    }

    let mySetWins = 0;
    let opponentSetWins = 0;
    for (const score of scores.values()) {
      const high = Math.max(score.me, score.opponent);
      const low = Math.min(score.me, score.opponent);
      const completed = (high === 11 && low <= 9) || (high >= 12 && high - low === 2);
      if (!completed) continue;
      if (score.me > score.opponent) mySetWins += 1;
      else opponentSetWins += 1;
    }

    const winsRequired = match.bestOf === 7 ? 4 : 3;
    if (mySetWins < winsRequired && opponentSetWins < winsRequired) return 'pending';
    return mySetWins > opponentSetWins ? 'win' : 'loss';
  }

  private calculateMatchStats(results: MatchResultSummary[]): MatchStats {
    const wins = results.filter(({ result }) => result === 'win').length;
    const losses = results.filter(({ result }) => result === 'loss').length;
    const decided = wins + losses;
    return {
      total: results.length,
      winRate: decided ? Math.round((wins / decided) * 100) : 0,
    };
  }

  private filterMatchesByPeriod(results: MatchResultSummary[], period: PeriodFilter): MatchResultSummary[] {
    const cutoff = this.periodCutoff(period);
    if (!cutoff) return results;
    return results.filter(({ match }) => {
      const timestamp = Date.parse(match.createdAt);
      return !Number.isNaN(timestamp) && timestamp >= cutoff.getTime();
    });
  }

  private periodCutoff(period: PeriodFilter): Date | undefined {
    if (period === 'all') return undefined;
    const cutoff = new Date();
    cutoff.setHours(0, 0, 0, 0);
    if (period === 'year') cutoff.setFullYear(cutoff.getFullYear() - 1);
    else cutoff.setMonth(cutoff.getMonth() - (period === '6months' ? 6 : 3));
    return cutoff;
  }

  private buildReasonSummary(rallies: Rally[], winner: Rally['pointWinner']): ReasonSummary[] {
    const scopedRallies = rallies.filter((rally) => rally.pointWinner === winner);
    const counts = new Map<string, number>();
    for (const rally of scopedRallies) {
      const reason = (rally.resultTags.find((tag) => tag.trim()) ?? rally.endReason.trim()) || '未分類';
      const label = REASON_LABELS[reason] ?? reason;
      counts.set(label, (counts.get(label) ?? 0) + 1);
    }
    return [...counts.entries()]
      .map(([label, count]) => ({ label, count, ratio: this.percentage(count, scopedRallies.length) }))
      .sort((left, right) => right.count - left.count || left.label.localeCompare(right.label, 'ja'));
  }

  private percentage(value: number, total: number): number {
    return total ? (value / total) * 100 : 0;
  }

  private emptySummary(): DashboardSummary {
    return { pointsWon: 0, pointsLost: 0 };
  }
}
