import { candidateCounts, gamesWon, initialMobileMatchState, isMatchComplete, isSetComplete, nextServer, oppositeSide, pointRows, scorePoints, upsertCandidatePoint } from './mobile-match.logic';

function equal<T>(actual: T, expected: T, label: string): void {
  if (actual !== expected) throw new Error(`${label}: expected ${String(expected)}, received ${String(actual)}`);
}

const state = initialMobileMatchState();
const score = scorePoints(state.points, 1);
equal(score.me, 5, 'sample score: me');
equal(score.op, 3, 'sample score: opponent');
equal(pointRows(state.points, 1).at(-1)?.me, 5, 'row score recalculation');

equal(nextServer({ me: 0, op: 0 }, 'me'), 'me', 'opening server');
equal(nextServer({ me: 1, op: 0 }, 'me'), 'me', 'server before two points');
equal(nextServer({ me: 1, op: 1 }, 'me'), 'op', 'server after two points');
equal(nextServer({ me: 10, op: 10 }, 'me'), 'me', 'deuce opening server');
equal(nextServer({ me: 11, op: 10 }, 'me'), 'op', 'server alternates after deuce');
equal(nextServer({ me: 11, op: 11 }, 'me'), 'me', 'server alternates back after deuce');
equal(oppositeSide('me'), 'op', 'toggle my service to opponent');
equal(oppositeSide('op'), 'me', 'toggle opponent service to mine');
equal(isSetComplete({ me: 11, op: 9 }), true, 'set completes at 11 with a two-point lead');
equal(isSetComplete({ me: 11, op: 10 }), false, 'set continues at a one-point lead');
equal(isSetComplete({ me: 12, op: 10 }), true, 'deuce set completes with a two-point lead');
equal(isSetComplete({ me: 10, op: 12 }), true, 'opponent can complete the set');

function gamePoints(setNo: number, me: number, op: number): { setNo: number; pointWinner: 'me' | 'op' }[] {
  return [
    ...Array.from({ length: me }, () => ({ setNo, pointWinner: 'me' as const })),
    ...Array.from({ length: op }, () => ({ setNo, pointWinner: 'op' as const })),
  ];
}

const games = gamesWon([...gamePoints(1, 11, 8), ...gamePoints(2, 9, 11), ...gamePoints(3, 12, 10), ...gamePoints(4, 10, 9)]);
equal(games.me, 2, 'games won ignore an unfinished game');
equal(games.op, 1, 'games won by opponent');
equal(gamesWon([]).me, 0, 'no games before the first point');
equal(isMatchComplete({ me: 2, op: 2 }, 5), false, 'best of 5 continues at 2-2');
equal(isMatchComplete({ me: 3, op: 1 }, 5), true, 'best of 5 completes at 3 games');
equal(isMatchComplete({ me: 2, op: 3 }, 5), true, 'opponent can complete the match in the last game');
equal(isMatchComplete({ me: 3, op: 1 }, 7), false, 'best of 7 continues at 3 games');
equal(isMatchComplete({ me: 0, op: 4 }, 7), true, 'best of 7 completes at 4 games');

const counts = candidateCounts(state.candidates);
equal(counts.confirmed, 38, 'confirmed candidates');
equal(counts.unconfirmed, 5, 'unconfirmed candidates');
equal(counts.review, 2, 'review candidates');

const candidate = state.candidates.find((item) => item.id === 39);
if (!candidate) throw new Error('candidate 39 missing');
const firstUpsert = upsertCandidatePoint(state.points, candidate);
const secondUpsert = upsertCandidatePoint(firstUpsert.points, { ...candidate, linkedPointId: firstUpsert.pointId });
equal(firstUpsert.points.length, 8, 'linked candidate does not duplicate sample point');
equal(secondUpsert.points.length, 8, 'repeated approval does not duplicate point');

console.log('mobile match logic: 29 checks passed');
