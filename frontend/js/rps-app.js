/* Rock Paper Scissors UI + input wiring.
 * Reuses the existing Hand Cricket MediaPipe pipeline (gesture-spec.js,
 * hand-gestures.js, camera-input.js -> window.HCCamera) for camera input.
 * Manual buttons always work, with or without camera permission. */
'use strict';

(function () {
  const E = window.RPSEngine;
  const $ = (id) => document.getElementById(id);

  const MOVE_LABEL = { rock: 'ROCK', paper: 'PAPER', scissors: 'SCISSORS' };
  // Inline SVG icons: rendered synchronously with the move, so the arena
  // never depends on an async image request or a text placeholder.
  const MOVE_SVG = {
    rock: `<svg viewBox="0 0 64 64" fill="none" stroke="#7df9ff" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" role="img" aria-label="Rock fist">
  <path d="M20 29V20a4.5 4.5 0 0 1 9 0v8"/>
  <path d="M29 28v-7a4.5 4.5 0 0 1 9 0v8"/>
  <path d="M38 29v-4a4.5 4.5 0 0 1 9 0v11"/>
  <path d="M47 34c4 0 7 3 6 7l-2 9c-1 6-6 10-12 10h-9c-6 0-10-3-12-8l-4-9c-2-5 0-9 4-10 3-1 6 0 8 3l2 3"/>
  <path d="M20 29c-4 1-6 5-4 9"/>
  <path d="M24 45h20"/>
</svg>`,
    paper: `<svg viewBox="0 0 64 64" fill="none" stroke="#7df9ff" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" role="img" aria-label="Paper open hand">
  <path d="M23 33V16a4.5 4.5 0 0 1 9 0v13"/>
  <path d="M32 29V13a4.5 4.5 0 0 1 9 0v16"/>
  <path d="M41 29V17a4.5 4.5 0 0 1 9 0v17"/>
  <path d="M23 32l-6-6a4.5 4.5 0 0 0-7 5l9 17c2 4 6 6 11 6h8c7 0 12-5 12-12V31"/>
</svg>`,
    scissors: `<svg viewBox="0 0 64 64" fill="none" stroke="#7df9ff" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" role="img" aria-label="Scissors two fingers">
  <circle cx="17" cy="46" r="6"/>
  <circle cx="43" cy="46" r="6"/>
  <path d="M21 41 44 11"/>
  <path d="M39 41 20 11"/>
  <circle cx="32" cy="30" r="2.2"/>
</svg>`,
  };
  const READY_SVG = `<svg viewBox="0 0 64 64" fill="currentColor" aria-hidden="true">
  <circle cx="18" cy="32" r="3.4"/>
  <circle cx="32" cy="32" r="3.4"/>
  <circle cx="46" cy="32" r="3.4"/>
</svg>`;

  let match = E.createMatch(5);
  let pendingAi = null; // locked BEFORE player input (fairness)
  let accepting = false;
  let revealTimer = null;
  let nextTimer = null;
  let cameraOpen = false;

  function clearTimers() {
    if (revealTimer !== null) { clearTimeout(revealTimer); revealTimer = null; }
    if (nextTimer !== null) { clearTimeout(nextTimer); nextTimer = null; }
  }

  function setPhase(text) {
    const el = $('rpsPhase');
    if (el) el.textContent = text;
  }

  function renderScore() {
    $('rpsYouScore').textContent = String(match.playerScore);
    $('rpsCpuScore').textContent = String(match.aiScore);
  }

  function setButtonsLocked(locked) {
    document.querySelectorAll('.rps-btn').forEach((b) => { b.disabled = locked; });
  }

  function renderIcon(icon, move) {
    if (!icon) return;
    if (move && MOVE_SVG[move]) {
      icon.innerHTML = MOVE_SVG[move];
      icon.dataset.move = move;
    } else {
      icon.innerHTML = READY_SVG;
      delete icon.dataset.move;
    }
  }

  function resetCards() {
    // Keep the last rendered move icons visible through the transition;
    // only the labels and reveal glow reset for the next round.
    $('rpsYouName').textContent = 'READY';
    $('rpsCpuName').textContent = 'WAITING';
    $('rpsYouCard').classList.remove('revealed');
    $('rpsCpuCard').classList.remove('revealed');
  }

  function showMove(who, move) {
    const icon = who === 'you' ? $('rpsYouIcon') : $('rpsCpuIcon');
    const name = who === 'you' ? $('rpsYouName') : $('rpsCpuName');
    const card = who === 'you' ? $('rpsYouCard') : $('rpsCpuCard');
    renderIcon(icon, move);
    name.textContent = MOVE_LABEL[move];
    card.classList.add('revealed');
  }

  function setCameraInput(enabled) {
    if (!cameraOpen || !window.HCCamera) return;
    try { window.HCCamera.setInputEnabled(enabled); } catch (e) {}
  }

  function startRound() {
    clearTimers();
    if (match.over) return;
    // FAIRNESS: the AI commits its move now, before any player input exists.
    pendingAi = E.chooseAiMove(Math.random);
    accepting = true;
    setButtonsLocked(false);
    resetCards();
    const result = $('rpsResult');
    result.className = 'rps-round-result';
    result.textContent = 'Choose your move';
    setPhase('ROUND ' + match.round);
    $('rpsMatchBanner').classList.add('hidden');
    $('rpsHint').classList.add('hidden');
    setCameraInput(true);
  }

  function finishMatch() {
    accepting = false;
    setButtonsLocked(true);
    setPhase('MATCH OVER');
    const banner = $('rpsMatchBanner');
    const won = match.winner === 'player';
    banner.classList.remove('hidden');
    banner.classList.toggle('win', won);
    banner.classList.toggle('lose', !won);
    $('rpsMatchText').textContent = won ? 'YOU WIN THE MATCH' : 'AI WINS THE MATCH';
    setCameraInput(false);
  }

  function handleMove(move, source) {
    if (!accepting || match.over) return;
    if (E.MOVES.indexOf(move) === -1) return;
    if (!pendingAi) return;

    accepting = false;
    setButtonsLocked(true);
    setCameraInput(false);
    showMove('you', move);
    const result = $('rpsResult');
    result.className = 'rps-round-result';
    result.textContent = source === 'camera' ? 'GESTURE LOCKED…' : 'MOVE LOCKED…';

    // The AI move was already chosen in startRound — never re-rolled here.
    const aiMove = pendingAi;
    pendingAi = null;

    revealTimer = setTimeout(function () {
      revealTimer = null;
      showMove('cpu', aiMove);
      const outcome = E.judge(move, aiMove);
      match = E.applyRound(match, outcome);
      renderScore();

      result.className = 'rps-round-result ' + outcome;
      result.textContent = outcome === 'win'
        ? 'YOU WIN THE ROUND'
        : outcome === 'lose'
          ? 'AI WINS THE ROUND'
          : 'DRAW — NO POINT';

      if (match.over) {
        finishMatch();
      } else {
        nextTimer = setTimeout(startRound, 1250);
      }
    }, 420);
  }

  function handleGesture(n) {
    const move = E.moveFromGesture(n);
    const hint = $('rpsHint');
    if (!move) {
      hint.textContent = 'Gesture ' + n + ' is not used here. Show a fist (Rock), two fingers (Scissors), or an open hand (Paper), then remove your hand to reset.';
      hint.classList.remove('hidden');
      return;
    }
    hint.classList.add('hidden');
    handleMove(move, 'camera');
  }

  function flashGestureButton(n) {
    const move = E.moveFromGesture(n);
    if (!move) return;
    const btn = document.querySelector('.rps-btn[data-move="' + move + '"]');
    if (!btn) return;
    btn.classList.remove('gesture-hit');
    void btn.offsetWidth;
    btn.classList.add('gesture-hit');
    setTimeout(function () { btn.classList.remove('gesture-hit'); }, 320);
  }

  // ---------- camera mode: reuse window.HCCamera from camera-input.js ----------
  function openCamera() {
    if (!window.HCCamera) return;
    const panel = $('rpsCamPanel');
    panel.classList.remove('hidden');
    $('btnRpsCamera').classList.add('hidden');
    $('rpsHint').classList.add('hidden');
    cameraOpen = true;
    window.HCCamera.start({
      sink: { provide: function (n) { handleGesture(n); } },
      isAccepting: function () { return accepting && !match.over; },
      onConfirm: function (n) { flashGestureButton(n); },
    }).then(function () {
      if (!(accepting && !match.over)) {
        try { window.HCCamera.setInputEnabled(false); } catch (e) {}
      }
    }).catch(function () {
      // Panel already shows the friendly error; manual buttons still work.
    });
  }

  function closeCamera() {
    try { if (window.HCCamera) window.HCCamera.stop(); } catch (e) {}
    cameraOpen = false;
    $('rpsCamPanel').classList.add('hidden');
    $('btnRpsCamera').classList.remove('hidden');
    $('rpsHint').classList.add('hidden');
  }

  function cleanup() {
    clearTimers();
    try { if (window.HCCamera) window.HCCamera.stop(); } catch (e) {}
  }

  // If the browser restores this page from its back/forward cache, the
  // camera was stopped on pagehide. Close the stale camera panel and make
  // sure the current round is playable again (scores are kept).
  function recoverFromCache() {
    if (cameraOpen) closeCamera();
    clearTimers();
    if (match.over) {
      finishMatch();
      return;
    }
    pendingAi = null;
    accepting = false;
    startRound();
  }

  function replay() {
    clearTimers();
    pendingAi = null;
    accepting = false;
    match = E.createMatch(5);
    renderScore();
    $('rpsMatchBanner').classList.add('hidden');
    startRound();
  }

  function init() {
    renderScore();
    renderIcon($('rpsYouIcon'), null);
    renderIcon($('rpsCpuIcon'), null);
    document.querySelectorAll('.rps-btn').forEach(function (btn) {
      btn.addEventListener('click', function () {
        handleMove(btn.dataset.move, 'buttons');
      });
    });
    $('rpsReplay').addEventListener('click', replay);
    $('btnRpsCamera').addEventListener('click', openCamera);
    $('btnRpsCamBack').addEventListener('click', closeCamera);
    window.addEventListener('pagehide', cleanup);
    window.addEventListener('beforeunload', cleanup);
    window.addEventListener('pageshow', function (ev) {
      if (ev && ev.persisted) recoverFromCache();
    });
    startRound();
  }

  document.addEventListener('DOMContentLoaded', init);
})();
