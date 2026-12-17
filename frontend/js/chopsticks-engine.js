/* Hand Chopsticks rules engine. Pure logic only — no DOM, no camera.
 *
 * Two local players (p1, p2), each with two hands. Every hand starts with
 * 1 finger. A turn has two steps:
 *   1. selectAttacker(state, handIndex) — choose one of your active hands
 *   2. selectTarget(state, targetHandIndex) — tap one of the opponent's
 *      active hands; the attacker's count is added to the target.
 * A hand reaching 5+ fingers is eliminated (active: false). The first
 * player to eliminate both opponent hands wins.
 *
 * Every function is pure: it returns a new state and never mutates input.
 */
'use strict';

(function () {
  const PLAYERS = Object.freeze(['p1', 'p2']);
  const HAND_COUNT = 2;
  const ELIMINATE_AT = 5;

  function fail(reason) {
    return { ok: false, reason: reason };
  }

  function otherPlayer(player) {
    return player === 'p1' ? 'p2' : player === 'p2' ? 'p1' : null;
  }

  function normalizeHandIndex(index) {
    if (typeof index !== 'number' || !Number.isInteger(index)) return null;
    if (index < 0 || index >= HAND_COUNT) return null;
    return index;
  }

  function cloneState(state) {
    return {
      turn: state.turn,
      phase: state.phase,
      selectedAttack: state.selectedAttack,
      winner: state.winner,
      hands: {
        p1: state.hands.p1.map(function (h) { return { count: h.count, active: h.active }; }),
        p2: state.hands.p2.map(function (h) { return { count: h.count, active: h.active }; }),
      },
      history: state.history.map(function (h) { return Object.assign({}, h); }),
      moveNumber: state.moveNumber,
    };
  }

  function createGame() {
    return {
      turn: 'p1',
      phase: 'select-attack',
      selectedAttack: null,
      winner: null,
      hands: {
        p1: [{ count: 1, active: true }, { count: 1, active: true }],
        p2: [{ count: 1, active: true }, { count: 1, active: true }],
      },
      history: [],
      moveNumber: 0,
    };
  }

  function activeHandIndices(hands) {
    const out = [];
    if (!Array.isArray(hands)) return out;
    for (let i = 0; i < hands.length; i += 1) {
      if (hands[i] && hands[i].active) out.push(i);
    }
    return out;
  }

  function activeHands(state, player) {
    if (!state || !state.hands || !state.hands[player]) return [];
    return activeHandIndices(state.hands[player]);
  }

  function selectAttacker(state, handIndex) {
    if (!state) return fail('no-game');
    if (state.winner || state.phase === 'over') return fail('game-over');
    if (state.phase !== 'select-attack') return fail('wrong-phase');
    const idx = normalizeHandIndex(handIndex);
    if (idx === null) return fail('invalid-hand');
    const hand = state.hands[state.turn][idx];
    if (!hand || !hand.active) return fail('inactive-hand');
    const next = cloneState(state);
    next.selectedAttack = idx;
    next.phase = 'select-target';
    return { ok: true, state: next };
  }

  function cancelSelection(state) {
    if (!state) return fail('no-game');
    if (state.winner || state.phase === 'over') return fail('game-over');
    if (state.phase !== 'select-target') return fail('wrong-phase');
    const next = cloneState(state);
    next.selectedAttack = null;
    next.phase = 'select-attack';
    return { ok: true, state: next };
  }

  function selectTarget(state, targetHandIndex) {
    if (!state) return fail('no-game');
    if (state.winner || state.phase === 'over') return fail('game-over');
    if (state.phase !== 'select-target' || state.selectedAttack === null) {
      return fail('no-attacker');
    }
    const idx = normalizeHandIndex(targetHandIndex);
    if (idx === null) return fail('invalid-hand');

    const attackerPlayer = state.turn;
    const defenderPlayer = otherPlayer(attackerPlayer);
    const attacker = state.hands[attackerPlayer][state.selectedAttack];
    if (!attacker || !attacker.active) return fail('inactive-hand');
    const target = state.hands[defenderPlayer][idx];
    if (!target || !target.active) return fail('inactive-hand');

    const before = target.count;
    const after = before + attacker.count;
    const eliminated = after >= ELIMINATE_AT;

    const next = cloneState(state);
    next.hands[defenderPlayer][idx].count = after;
    next.hands[defenderPlayer][idx].active = !eliminated;
    next.moveNumber += 1;
    next.history.push({
      move: next.moveNumber,
      turn: attackerPlayer,
      attackerHand: state.selectedAttack,
      attackerCount: attacker.count,
      targetPlayer: defenderPlayer,
      targetHand: idx,
      targetBefore: before,
      targetAfter: after,
      eliminated: eliminated,
    });

    const defenderOut = next.hands[defenderPlayer].every(function (h) { return !h.active; });
    let winner = null;
    if (defenderOut) {
      winner = attackerPlayer;
      next.winner = winner;
      next.phase = 'over';
      next.selectedAttack = null;
    } else {
      next.turn = defenderPlayer;
      next.phase = 'select-attack';
      next.selectedAttack = null;
    }

    return {
      ok: true,
      state: next,
      outcome: {
        attackerPlayer: attackerPlayer,
        defenderPlayer: defenderPlayer,
        attackerHand: state.selectedAttack,
        attackerCount: attacker.count,
        targetHand: idx,
        targetBefore: before,
        targetAfter: after,
        eliminated: eliminated,
        winner: winner,
      },
    };
  }

  /** Convenience: validate and apply an entire turn in one call. */
  function applyMove(state, attackerHandIndex, targetHandIndex) {
    const first = selectAttacker(state, attackerHandIndex);
    if (!first.ok) return first;
    return selectTarget(first.state, targetHandIndex);
  }

  const api = {
    PLAYERS: PLAYERS,
    HAND_COUNT: HAND_COUNT,
    ELIMINATE_AT: ELIMINATE_AT,
    otherPlayer: otherPlayer,
    createGame: createGame,
    activeHandIndices: activeHandIndices,
    activeHands: activeHands,
    selectAttacker: selectAttacker,
    cancelSelection: cancelSelection,
    selectTarget: selectTarget,
    applyMove: applyMove,
  };

  if (typeof window !== 'undefined') window.HCChopsticksEngine = api;
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
})();
