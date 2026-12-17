/* Hand Chopsticks UI + manual/camera input wiring.
 *
 * Rules live in chopsticks-engine.js. Camera input reuses the existing
 * MediaPipe pipeline (gesture-spec.js, hand-gestures.js, camera-input.js)
 * in strict validation mode; chopsticks-gesture.js inspects all five fingers
 * and accepts only exact gesture 1 (Hand 1) or gesture 2 (Hand 2).
 */
'use strict';

(function () {
  const E = window.HCChopsticksEngine;
  const G = window.HCChopsticksGesture;
  const $ = (id) => document.getElementById(id);

  const PLAYER_LABEL = { p1: 'PLAYER 1', p2: 'PLAYER 2' };
  const HAND_LABEL = ['HAND 1', 'HAND 2'];
  const INVALID_TEXT = 'Invalid Hand Gesture. Please show a clear hand.';

  let game = E.createGame();
  let cameraOpen = false;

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

  function renderHand(player, index) {
    const hand = game.hands[player][index];
    const el = handEl(player, index);
    if (!el) return;

    const active = !!hand.active;
    const isTurnPlayer = !game.winner && game.turn === player;
    const selectable = !game.winner && active && (
      (game.phase === 'select-attack' && isTurnPlayer) ||
      (game.phase === 'select-target' && !isTurnPlayer)
    );
    const selected = !game.winner && game.phase === 'select-target' &&
      isTurnPlayer && game.selectedAttack === index;
    const targetable = !game.winner && game.phase === 'select-target' &&
      !isTurnPlayer && active;

    el.classList.toggle('active', active);
    el.classList.toggle('eliminated', !active);
    el.classList.toggle('selectable', selectable);
    el.classList.toggle('selected', selected);
    el.classList.toggle('targetable', targetable);
    el.setAttribute('aria-disabled', selectable ? 'false' : 'true');
    el.setAttribute('aria-pressed', selected ? 'true' : 'false');
    el.setAttribute('aria-label',
      PLAYER_LABEL[player] + ' ' + HAND_LABEL[index] + ', ' +
      (active ? fingerText(hand.count) : 'eliminated') +
      (selectable ? ', selectable' : ''));

    const countEl = el.querySelector('.chop-hand-count');
    if (countEl) countEl.textContent = String(hand.count);
    const stateEl = el.querySelector('.chop-hand-state');
    if (stateEl) stateEl.textContent = active ? 'ACTIVE' : 'ELIMINATED';
    const pips = el.querySelectorAll('.chop-hand-fingers i');
    for (let i = 0; i < pips.length; i += 1) {
      pips[i].classList.toggle('on', active && i < hand.count);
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
    const p1 = $('chopP1');
    const p2 = $('chopP2');
    if (p1) p1.classList.toggle('active-turn', !winner && turn === 'p1');
    if (p2) p2.classList.toggle('active-turn', !winner && turn === 'p2');

    const phaseEl = $('chopPhase');
    if (phaseEl) phaseEl.textContent = winner ? 'GAME OVER' : (turn === 'p1' ? 'P1 TURN' : 'P2 TURN');

    const turnEl = $('chopTurn');
    if (turnEl) turnEl.textContent = winner ? PLAYER_LABEL[winner] + ' WINS' : PLAYER_LABEL[turn] + "'S TURN";

    const promptEl = $('chopPrompt');
    if (promptEl) {
      let prompt;
      if (winner) {
        prompt = 'Both opponent hands eliminated. Start a new game to play again.';
      } else if (game.phase === 'select-attack') {
        prompt = PLAYER_LABEL[turn] + ': select one of your active hands.';
      } else {
        const atk = game.hands[turn][game.selectedAttack];
        prompt = PLAYER_LABEL[turn] + ': tap an active opponent hand with ' +
          HAND_LABEL[game.selectedAttack] + ' (' + fingerText(atk.count) + ').';
      }
      promptEl.textContent = prompt;
    }

    const camStep = $('chopCamStep');
    if (camStep) {
      if (winner) camStep.textContent = 'Game over — start a new game.';
      else if (game.phase === 'select-attack') camStep.textContent = 'STEP 1 · Show 1 finger for Hand 1 or 2 fingers for Hand 2';
      else camStep.textContent = 'STEP 2 · Show 1 finger for opponent Hand 1 or 2 fingers for opponent Hand 2';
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
        if (resultText) resultText.textContent = PLAYER_LABEL[winner] + ' WINS!';
      } else {
        banner.classList.add('hidden');
        banner.classList.remove('p1-win', 'p2-win');
      }
    }

    renderHistory();
  }

  function onHandClick(player, handIndex) {
    if (game.winner) {
      setMessage('Game over. Start a new game to play again.');
      return;
    }

    if (game.phase === 'select-attack') {
      if (player !== game.turn) {
        setMessage('It is ' + PLAYER_LABEL[game.turn] + "'s turn. Select your own active hand.");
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
      setMessage('');
      render();
      return;
    }

    if (game.phase === 'select-target') {
      if (player === game.turn) {
        if (game.selectedAttack === handIndex) {
          const cancel = E.cancelSelection(game);
          if (cancel.ok) {
            game = cancel.state;
            setMessage('Selection cleared.');
            render();
          }
        } else {
          setMessage('Now tap one of ' + PLAYER_LABEL[E.otherPlayer(game.turn)] + "'s active hands.");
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
      const o = res.outcome;
      let msg = PLAYER_LABEL[o.attackerPlayer] + ' ' + HAND_LABEL[o.attackerHand] +
        ' hits ' + PLAYER_LABEL[o.defenderPlayer] + ' ' + HAND_LABEL[o.targetHand] +
        ': ' + o.targetBefore + ' + ' + o.attackerCount + ' = ' + o.targetAfter +
        (o.eliminated ? ' — ELIMINATED!' : '.');
      if (o.winner) msg = PLAYER_LABEL[o.winner] + ' wins! Both opponent hands eliminated.';
      setMessage(msg);
      render();
    }
  }

  function onCameraValue(value) {
    if (game.winner) return;
    const handIndex = Number(value) - 1;
    if (handIndex !== 0 && handIndex !== 1) return;
    if (game.phase === 'select-attack') {
      onHandClick(game.turn, handIndex);
    } else if (game.phase === 'select-target') {
      onHandClick(E.otherPlayer(game.turn), handIndex);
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
      isAccepting: function () { return !game.winner; },
      strict: true,
      maxHands: 2,
      validate: function (landmarks, handCount) {
        return window.HCChopsticksGesture.validate(landmarks, handCount);
      },
      onInvalid: function (reason) { setInvalid(reason); },
    }).then(function () {
      if (game.winner) {
        try { window.HCCamera.setInputEnabled(false); } catch (e) {}
      }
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
    try { if (window.HCCamera) window.HCCamera.stop(); } catch (e) {}
  }

  function resetGame() {
    game = E.createGame();
    setMessage('');
    setInvalid(null);
    render();
  }

  function newGame() {
    if (cameraOpen) closeCamera();
    resetGame();
  }

  function restart() {
    if (cameraOpen) closeCamera();
    resetGame();
    setMessage('Game restarted. Player 1 begins.');
  }

  function recoverFromCache() {
    if (cameraOpen) closeCamera();
    setInvalid(null);
    render();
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
