/* Hand Chopsticks UI + manual/camera input wiring — Player vs AI.
 *
 * You are always Player 1 (p1); the AI is always Player 2 (p2).
 * Rules live in chopsticks-engine.js and the AI decision logic lives in
 * chopsticks-ai.js (same rules, depth-limited strategic search). Camera
 * input reuses the existing MediaPipe pipeline (gesture-spec.js,
 * hand-gestures.js, camera-input.js) in strict validation mode;
 * chopsticks-gesture.js inspects all five fingers and accepts only exact
 * gesture 1 (Hand 1) or gesture 2 (Hand 2).
 */
'use strict';

(function () {
  const E = window.HCChopsticksEngine;
  const G = window.HCChopsticksGesture;
  const $ = (id) => document.getElementById(id);

  const PLAYER_LABEL = { p1: 'YOU', p2: 'AI' };
  const HAND_LABEL = ['HAND 1', 'HAND 2'];
  const INVALID_TEXT = 'Invalid Hand Gesture. Please show a clear hand.';
  const AI_THINK_MS = 900;

  let game = E.createGame();
  let cameraOpen = false;
  let aiThinking = false;
  let aiTimer = null;
  let aiToken = 0;
  let aiSelection = null; // last AI move: { attackerHand, targetHand, eliminated }

  function handEl(player, index) {
    return $('chop' + player.toUpperCase() + 'H' + index);
  }

  function fingerText(n) {
    return n + (n === 1 ? ' finger' : ' fingers');
  }

  function setMessage(text) {
    const el = $('chopMessage');
    if (el) el.textContent = text || '';
  }

  function setInvalid(reason) {
    const el = $('chopInvalid');
    if (!el) return;
    if (reason) {
      el.textContent = (G && G.INVALID_MESSAGE) || INVALID_TEXT;
      el.classList.remove('hidden');
    } else {
      el.classList.add('hidden');
      el.textContent = '';
    }
  }

  function targetName(player, handIndex) {
    return (player === 'p1' ? 'YOUR ' : 'AI ') + HAND_LABEL[handIndex];
  }

  function formatMoveMessage(o) {
    if (o.winner === 'p1') return 'You win! Both AI hands eliminated.';
    if (o.winner === 'p2') return 'AI wins! Both of your hands eliminated.';
    const attackerName = (o.attackerPlayer === 'p1' ? 'YOUR ' : 'AI ') + HAND_LABEL[o.attackerHand];
    return attackerName + ' attacks ' + targetName(o.defenderPlayer, o.targetHand) + ': ' +
      o.targetBefore + ' + ' + o.attackerCount + ' = ' + o.targetAfter +
      (o.eliminated ? ' — ELIMINATED!' : '.');
  }

  function renderHand(player, index) {
    const hand = game.hands[player][index];
    const el = handEl(player, index);
    if (!el) return;

    const active = !!hand.active;
    const humanTurn = !game.winner && game.turn === 'p1' && !aiThinking;
    const selectable = humanTurn && player === 'p1' && active &&
      game.phase === 'select-attack';
    const selected = humanTurn && player === 'p1' && active &&
      game.phase === 'select-target' && game.selectedAttack === index;
    const targetable = humanTurn && player === 'p2' && active &&
      game.phase === 'select-target';
    const aiAttacker = !!aiSelection && player === 'p2' &&
      aiSelection.attackerHand === index;
    const aiTarget = !!aiSelection && player === 'p1' &&
      aiSelection.targetHand === index;

    el.classList.toggle('active', active);
    el.classList.toggle('eliminated', !active);
    el.classList.toggle('selectable', selectable);
    el.classList.toggle('selected', selected);
    el.classList.toggle('targetable', targetable);
    el.classList.toggle('ai-attacker', aiAttacker);
    el.classList.toggle('ai-target', aiTarget);
    // Human controls are disabled while the AI thinks or takes its turn.
    const aiBusy = !game.winner && (game.turn === 'p2' || aiThinking);
    el.disabled = aiBusy;
    el.setAttribute('aria-disabled', (selectable || selected || targetable) ? 'false' : 'true');
    el.setAttribute('aria-pressed', selected ? 'true' : 'false');
    el.setAttribute('aria-label',
      PLAYER_LABEL[player] + ' ' + HAND_LABEL[index] + ', ' +
      (active ? fingerText(hand.count) : 'eliminated') +
      (selectable ? ', selectable' : '') +
      (aiAttacker ? ', AI attacker' : '') +
      (aiTarget ? ', AI target' : ''));

    const countEl = el.querySelector('.chop-hand-count');
    if (countEl) countEl.textContent = String(hand.count);
    const stateEl = el.querySelector('.chop-hand-state');
    if (stateEl) stateEl.textContent = active ? 'ACTIVE' : 'ELIMINATED';
    const pips = el.querySelectorAll('.chop-hand-fingers i');
    const shown = Math.min(hand.count, pips.length);
    for (let i = 0; i < pips.length; i += 1) {
      pips[i].classList.toggle('on', i < shown);
    }
  }

  function renderHistory() {
    const list = $('chopHistory');
    if (!list) return;
    list.innerHTML = '';
    if (!game.history.length) {
      const li = document.createElement('li');
      li.className = 'chop-history-empty';
      li.textContent = 'No moves yet.';
      list.appendChild(li);
      return;
    }
    game.history.forEach(function (m) {
      const li = document.createElement('li');
      li.className = 'chop-history-item' + (m.eliminated ? ' eliminated-move' : '');
      li.textContent = '#' + m.move + '  ' + PLAYER_LABEL[m.turn] + ' ' + HAND_LABEL[m.attackerHand] +
        ' (' + m.attackerCount + ')  →  ' + PLAYER_LABEL[m.targetPlayer] + ' ' +
        HAND_LABEL[m.targetHand] + ': ' + m.targetBefore + ' + ' + m.attackerCount +
        ' = ' + m.targetAfter + (m.eliminated ? '  ·  ELIMINATED' : '');
      list.appendChild(li);
    });
    if (typeof list.scrollTop === 'number') list.scrollTop = list.scrollHeight;
  }

  function render() {
    const turn = game.turn;
    const winner = game.winner;
    const humanTurn = !winner && turn === 'p1' && !aiThinking;
    const aiTurn = !winner && turn === 'p2';
    const p1 = $('chopP1');
    const p2 = $('chopP2');
    if (p1) p1.classList.toggle('active-turn', humanTurn);
    if (p2) {
      p2.classList.toggle('active-turn', aiTurn);
      p2.classList.toggle('thinking', aiThinking);
    }

    const phaseEl = $('chopPhase');
    if (phaseEl) phaseEl.textContent = winner ? 'GAME OVER' : (turn === 'p1' ? 'YOUR TURN' : 'AI TURN');

    const turnEl = $('chopTurn');
    if (turnEl) {
      turnEl.textContent = winner
        ? (winner === 'p1' ? 'YOU WIN' : 'AI WINS')
        : (turn === 'p1' ? 'YOUR TURN' : "AI'S TURN");
    }

    const thinkingEl = $('chopThinking');
    if (thinkingEl) thinkingEl.classList.toggle('hidden', !aiThinking);

    const promptEl = $('chopPrompt');
    if (promptEl) {
      let prompt;
      if (winner) {
        prompt = 'Both opponent hands eliminated. Start a new game to play again.';
      } else if (aiThinking) {
        prompt = 'AI is choosing its next move…';
      } else if (turn === 'p2') {
        prompt = 'AI is taking its turn…';
      } else if (game.phase === 'select-attack') {
        prompt = 'YOUR TURN: select one of your active hands.';
      } else {
        const atk = game.hands[turn][game.selectedAttack];
        prompt = 'YOUR TURN: tap an active AI hand with ' +
          HAND_LABEL[game.selectedAttack] + ' (' + fingerText(atk.count) + ').';
      }
      promptEl.textContent = prompt;
    }

    const camStep = $('chopCamStep');
    if (camStep) {
      if (winner) camStep.textContent = 'Game over — start a new game.';
      else if (aiTurn || aiThinking) camStep.textContent = 'AI is taking its turn — wait for your turn.';
      else if (game.phase === 'select-attack') camStep.textContent = 'STEP 1 · Show 1 finger for Hand 1 or 2 fingers for Hand 2';
      else camStep.textContent = 'STEP 2 · Show 1 finger for AI Hand 1 or 2 fingers for AI Hand 2';
    }

    renderHand('p1', 0);
    renderHand('p1', 1);
    renderHand('p2', 0);
    renderHand('p2', 1);

    const banner = $('chopResultBanner');
    if (banner) {
      if (winner) {
        banner.classList.remove('hidden');
        banner.classList.toggle('p1-win', winner === 'p1');
        banner.classList.toggle('p2-win', winner === 'p2');
        const resultText = $('chopResultText');
        if (resultText) resultText.textContent = winner === 'p1' ? 'YOU WIN!' : 'AI WINS!';
      } else {
        banner.classList.add('hidden');
        banner.classList.remove('p1-win', 'p2-win');
      }
    }

    renderHistory();
  }

  function syncCameraGate() {
    if (!window.HCCamera) return;
    try {
      if (typeof window.HCCamera.isActive === 'function' && window.HCCamera.isActive()) {
        window.HCCamera.setInputEnabled(!game.winner && game.turn === 'p1' && !aiThinking);
      }
    } catch (e) { /* manual controls still work */ }
  }

  function cancelAiTimer() {
    aiToken += 1;
    if (aiTimer !== null) {
      clearTimeout(aiTimer);
      aiTimer = null;
    }
    aiThinking = false;
  }

  function scheduleAiTurn() {
    cancelAiTimer();
    if (game.winner || game.turn !== 'p2') {
      render();
      syncCameraGate();
      return;
    }
    aiThinking = true;
    aiSelection = null;
    const token = aiToken;
    render();
    syncCameraGate();
    aiTimer = setTimeout(function () {
      aiTimer = null;
      if (token !== aiToken) return;
      runAiTurn();
    }, AI_THINK_MS);
  }

  function runAiTurn() {
    if (game.winner || game.turn !== 'p2') {
      aiThinking = false;
      render();
      syncCameraGate();
      return;
    }
    const AI = window.HCChopsticksAI;
    let choice = null;
    try {
      choice = AI && typeof AI.chooseMove === 'function' ? AI.chooseMove(game) : null;
    } catch (e) {
      choice = null;
    }
    aiThinking = false;
    if (!choice || !choice.ok) {
      setMessage('AI could not find a move. Restart the game.');
      render();
      syncCameraGate();
      return;
    }
    game = choice.state;
    const o = choice.move;
    aiSelection = {
      attackerHand: o.attackerHand,
      targetHand: o.targetHand,
      eliminated: o.eliminated,
    };
    setMessage(formatMoveMessage(o));
    render();
    syncCameraGate();
  }

  function onHandClick(player, handIndex) {
    if (game.winner) {
      setMessage('Game over. Start a new game to play again.');
      return;
    }
    if (game.turn !== 'p1' || aiThinking) {
      setMessage('Wait for AI to finish its move.');
      return;
    }

    if (game.phase === 'select-attack') {
      if (player !== 'p1') {
        setMessage('Select one of your own active hands first.');
        return;
      }
      const res = E.selectAttacker(game, handIndex);
      if (!res.ok) {
        setMessage(res.reason === 'inactive-hand'
          ? 'That hand is eliminated. Choose an active hand.'
          : 'Invalid selection.');
        return;
      }
      game = res.state;
      aiSelection = null;
      setMessage('');
      render();
      return;
    }

    if (game.phase === 'select-target') {
      if (player === 'p1') {
        if (game.selectedAttack === handIndex) {
          const cancel = E.cancelSelection(game);
          if (cancel.ok) {
            game = cancel.state;
            setMessage('Selection cleared.');
            render();
          }
        } else {
          setMessage("Now tap one of AI's active hands.");
        }
        return;
      }
      const res = E.selectTarget(game, handIndex);
      if (!res.ok) {
        setMessage(res.reason === 'inactive-hand'
          ? 'That hand is eliminated. Choose an active target.'
          : 'Invalid target.');
        return;
      }
      game = res.state;
      aiSelection = null;
      setMessage(formatMoveMessage(res.outcome));
      render();
      if (!game.winner && game.turn === 'p2') scheduleAiTurn();
      else syncCameraGate();
    }
  }

  function onCameraValue(value) {
    if (game.winner || game.turn !== 'p1' || aiThinking) return;
    const handIndex = Number(value) - 1;
    if (handIndex !== 0 && handIndex !== 1) return;
    if (game.phase === 'select-attack') {
      onHandClick('p1', handIndex);
    } else if (game.phase === 'select-target') {
      onHandClick('p2', handIndex);
    }
  }

  // ---------- camera mode: reuse window.HCCamera from camera-input.js ----------
  function openCamera() {
    if (!window.HCCamera) return;
    const panel = $('chopCamPanel');
    if (panel) panel.classList.remove('hidden');
    const btn = $('btnChopCamera');
    if (btn) btn.classList.add('hidden');
    setInvalid(null);
    cameraOpen = true;
    window.HCCamera.start({
      sink: { provide: function (n) { onCameraValue(n); } },
      isAccepting: function () { return !game.winner && game.turn === 'p1' && !aiThinking; },
      strict: true,
      maxHands: 2,
      validate: function (landmarks, handCount) {
        return window.HCChopsticksGesture.validate(landmarks, handCount);
      },
      onInvalid: function (reason) { setInvalid(reason); },
    }).then(function () {
      syncCameraGate();
    }).catch(function () {
      // Panel shows the friendly camera error; manual controls still work.
    });
  }

  function closeCamera() {
    try { if (window.HCCamera) window.HCCamera.stop(); } catch (e) {}
    cameraOpen = false;
    const panel = $('chopCamPanel');
    if (panel) panel.classList.add('hidden');
    const btn = $('btnChopCamera');
    if (btn) btn.classList.remove('hidden');
    setInvalid(null);
  }

  function cleanup() {
    cancelAiTimer();
    try { if (window.HCCamera) window.HCCamera.stop(); } catch (e) {}
  }

  function resetGame() {
    cancelAiTimer();
    game = E.createGame();
    aiSelection = null;
    setMessage('');
    setInvalid(null);
    render();
    syncCameraGate();
  }

  function newGame() {
    if (cameraOpen) closeCamera();
    resetGame();
  }

  function restart() {
    if (cameraOpen) closeCamera();
    resetGame();
    setMessage('Game restarted. Your turn first.');
  }

  function recoverFromCache() {
    if (cameraOpen) closeCamera();
    cancelAiTimer();
    setInvalid(null);
    render();
    if (!game.winner && game.turn === 'p2') scheduleAiTurn();
  }

  function init() {
    document.querySelectorAll('.chop-hand').forEach(function (el) {
      el.addEventListener('click', function () {
        onHandClick(el.dataset.player, Number(el.dataset.hand));
      });
    });
    const btnNew = $('btnChopNew');
    if (btnNew) btnNew.addEventListener('click', newGame);
    const btnRestart = $('btnChopRestart');
    if (btnRestart) btnRestart.addEventListener('click', restart);
    const btnCam = $('btnChopCamera');
    if (btnCam) btnCam.addEventListener('click', openCamera);
    const btnCamBack = $('btnChopCamBack');
    if (btnCamBack) btnCamBack.addEventListener('click', closeCamera);

    window.addEventListener('pagehide', cleanup);
    window.addEventListener('beforeunload', cleanup);
    window.addEventListener('pageshow', function (ev) {
      if (ev && ev.persisted) recoverFromCache();
    });
    render();
  }

  document.addEventListener('DOMContentLoaded', init);
})();
