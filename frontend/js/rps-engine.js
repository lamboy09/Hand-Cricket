/* Rock Paper Scissors rules + fair AI. Pure logic only.
 * No DOM, no camera, no Hand Cricket engine code.
 *
 * Fairness contract: chooseAiMove() takes only an RNG (never the player's
 * move), so the AI's choice is committed before player input is resolved.
 */
'use strict';

(function () {
  const MOVES = Object.freeze(['rock', 'paper', 'scissors']);
  const BEATS = Object.freeze({ rock: 'scissors', scissors: 'paper', paper: 'rock' });
  const GESTURE_TO_MOVE = Object.freeze({ 0: 'rock', 2: 'scissors', 5: 'paper' });
  const DEFAULT_TARGET = 5;

  function validateMove(move) {
    if (MOVES.indexOf(move) === -1) {
      throw new Error('Invalid move: ' + move);
    }
    return move;
  }

  /** Map the existing Hand Cricket gesture numbers to RPS moves.
   *  0 (closed fist) = Rock, 2 (index + middle) = Scissors,
   *  5 (all five open) = Paper. Every other gesture returns null. */
  function moveFromGesture(n) {
    if (typeof n !== 'number' && typeof n !== 'string') return null;
    if (typeof n === 'string' && n.trim() === '') return null;
    const key = Number(n);
    if (!Number.isInteger(key)) return null;
    return GESTURE_TO_MOVE[key] || null;
  }

  /** Judge one round from the player's point of view. */
  function judge(playerMove, aiMove) {
    validateMove(playerMove);
    validateMove(aiMove);
    if (playerMove === aiMove) return 'draw';
    return BEATS[playerMove] === aiMove ? 'win' : 'lose';
  }

  /** Uniform random AI. Receives only an RNG, never the player's move. */
  function chooseAiMove(rng) {
    const r = typeof rng === 'function' ? rng() : Math.random();
    const clamped = Math.max(0, Math.min(0.999999999, Number(r) || 0));
    return MOVES[Math.floor(clamped * MOVES.length)];
  }

  function createMatch(target) {
    const t = Number.isInteger(target) && target > 0 ? target : DEFAULT_TARGET;
    return {
      playerScore: 0,
      aiScore: 0,
      round: 1,
      target: t,
      over: false,
      winner: null,
    };
  }

  /** Apply a round outcome without mutating the previous match object. */
  function applyRound(match, outcome) {
    const next = Object.assign({}, match);
    if (outcome === 'win') next.playerScore += 1;
    else if (outcome === 'lose') next.aiScore += 1;
    if (next.playerScore >= next.target) {
      next.over = true;
      next.winner = 'player';
    } else if (next.aiScore >= next.target) {
      next.over = true;
      next.winner = 'ai';
    } else {
      next.round += 1;
    }
    return next;
  }

  const api = {
    MOVES,
    BEATS,
    GESTURE_TO_MOVE,
    DEFAULT_TARGET,
    validateMove,
    moveFromGesture,
    judge,
    chooseAiMove,
    createMatch,
    applyRound,
  };

  if (typeof window !== 'undefined') window.RPSEngine = api;
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
})();
