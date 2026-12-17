/* Hand Chopsticks AI — Player 2.
 *
 * Pure decision logic. No DOM, no camera, no timers.
 *
 * The AI plays under exactly the same rules as the human by asking the
 * shared chopsticks-engine.js to validate/apply every candidate move.
 * It evaluates each legal move with a depth-limited minimax search over
 * the game tree (5 plies: AI, human, AI, human, AI) and a positional
 * evaluation for the horizon:
 *   - immediate wins and eliminations are recognised inside the search
 *   - opponent threats are answered (human replies are minimised)
 *   - finger totals and elimination opportunities break close choices
 *   - winning lines are taken quickly; losing lines are delayed
 * No hidden information, extra moves, or rule changes are used.
 */
'use strict';

(function () {
  const HUMAN_PLAYER = 'p1';
  const AI_PLAYER = 'p2';
  const SEARCH_DEPTH = 5;
  const WIN_SCORE = 100000;

  function activeCount(hand) {
    return hand && hand.active ? hand.count : 0;
  }

  function canonical(state) {
    return {
      p1: state.hands.p1.map(activeCount),
      p2: state.hands.p2.map(activeCount),
      turn: state.turn,
    };
  }

  function keyOf(c) {
    return c.p1[0] + ',' + c.p1[1] + '|' + c.p2[0] + ',' + c.p2[1] + '|' + c.turn;
  }

  function makeState(c) {
    function hands(list) {
      return list.map(function (n) {
        return { count: n, active: n > 0 };
      });
    }
    return {
      turn: c.turn,
      phase: 'select-attack',
      selectedAttack: null,
      winner: null,
      hands: { p1: hands(c.p1), p2: hands(c.p2) },
      history: [],
      moveNumber: 0,
    };
  }

  function isDead(list) {
    return list[0] === 0 && list[1] === 0;
  }

  function activeIndices(list) {
    const out = [];
    for (let i = 0; i < list.length; i += 1) {
      if (list[i] > 0) out.push(i);
    }
    return out;
  }

  function immediateThreats(attacker, defender) {
    let count = 0;
    const att = activeIndices(attacker);
    const def = activeIndices(defender);
    for (let i = 0; i < att.length; i += 1) {
      for (let j = 0; j < def.length; j += 1) {
        if (attacker[att[i]] + defender[def[j]] >= 5) count += 1;
      }
    }
    return count;
  }

  /** Static evaluation from the AI's perspective (used at the horizon). */
  function heuristic(c) {
    const humanDead = (c.p1[0] === 0 ? 1 : 0) + (c.p1[1] === 0 ? 1 : 0);
    const aiDead = (c.p2[0] === 0 ? 1 : 0) + (c.p2[1] === 0 ? 1 : 0);
    const aiSum = c.p2[0] + c.p2[1];
    const humanSum = c.p1[0] + c.p1[1];
    let score = 30 * humanDead - 30 * aiDead + 2 * aiSum - 2 * humanSum;
    score += 6 * immediateThreats(c.p2, c.p1);
    score -= 6 * immediateThreats(c.p1, c.p2);
    return score;
  }

  function search(c, E, depth, ply, memo) {
    if (isDead(c.p1)) return WIN_SCORE - ply; // AI eliminated both human hands
    if (isDead(c.p2)) return -WIN_SCORE + ply; // Human eliminated both AI hands
    if (depth <= 0) return heuristic(c);

    const key = keyOf(c) + '|d' + depth;
    if (memo.has(key)) return memo.get(key);

    const state = makeState(c);
    const actor = c.turn;
    const attacker = c[actor];
    const defender = c[actor === AI_PLAYER ? HUMAN_PLAYER : AI_PLAYER];
    const attackers = activeIndices(attacker);
    const targets = activeIndices(defender);
    const maximizing = actor === AI_PLAYER;
    let best = maximizing ? -Infinity : Infinity;

    for (let i = 0; i < attackers.length; i += 1) {
      for (let j = 0; j < targets.length; j += 1) {
        const res = E.applyMove(state, attackers[i], targets[j]);
        if (!res.ok) continue;
        const value = search(canonical(res.state), E, depth - 1, ply + 1, memo);
        if (maximizing) {
          if (value > best) best = value;
        } else if (value < best) {
          best = value;
        }
      }
    }

    // A valid non-terminal state always has at least one legal move.
    if (!Number.isFinite(best)) best = heuristic(c);
    memo.set(key, best);
    return best;
  }

  /**
   * Pick a legal move for the AI (Player 2).
   * Returns {ok:true, attackerHand, targetHand, state, move, score}
   * where `state`/`move` come from applying the chosen move with the engine.
   */
  function chooseMove(state, engine) {
    const E = engine || (typeof window !== 'undefined' && window.HCChopsticksEngine);
    if (!E) return { ok: false, reason: 'no-engine' };
    if (!state) return { ok: false, reason: 'no-game' };
    if (state.winner || state.phase === 'over') return { ok: false, reason: 'game-over' };
    if (state.turn !== AI_PLAYER) return { ok: false, reason: 'not-ai-turn' };
    if (state.phase !== 'select-attack') return { ok: false, reason: 'wrong-phase' };

    const root = canonical(state);
    if (isDead(root.p1) || isDead(root.p2)) return { ok: false, reason: 'game-over' };

    const memo = new Map();
    const attackers = activeIndices(root.p2);
    const targets = activeIndices(root.p1);
    let best = null;

    for (let i = 0; i < attackers.length; i += 1) {
      for (let j = 0; j < targets.length; j += 1) {
        const res = E.applyMove(state, attackers[i], targets[j]);
        if (!res.ok) continue;
        const childC = canonical(res.state);
        const score = search(childC, E, SEARCH_DEPTH - 1, 1, memo);
        const cand = {
          attackerHand: attackers[i],
          targetHand: targets[j],
          score: score,
          heur: heuristic(childC),
          res: res,
        };
        if (!best || cand.score > best.score ||
            (cand.score === best.score && cand.heur > best.heur)) {
          best = cand;
        }
      }
    }

    if (!best) return { ok: false, reason: 'no-moves' };
    return {
      ok: true,
      attackerHand: best.attackerHand,
      targetHand: best.targetHand,
      state: best.res.state,
      move: best.res.outcome,
      score: best.score,
    };
  }

  const api = {
    HUMAN_PLAYER: HUMAN_PLAYER,
    AI_PLAYER: AI_PLAYER,
    SEARCH_DEPTH: SEARCH_DEPTH,
    chooseMove: chooseMove,
    heuristic: heuristic,
  };

  if (typeof window !== 'undefined') window.HCChopsticksAI = api;
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
})();
