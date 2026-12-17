"""Tests for the two-game platform expansion and Rock Paper Scissors.

Covers:
- RPS rules engine (gesture mapping, outcomes, fair AI, scoring, match end)
- RPS UI flow under plain node (AI commits before player input, manual
  buttons, camera gestures, unsupported gestures, score, replay, cleanup)
- Static wiring of landing / Hand Cricket / RPS pages and Flask routes
"""
import json
import subprocess
import textwrap
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent


ENGINE_HARNESS = textwrap.dedent("""
    const fs = require('fs');
    const vm = require('vm');
    const sandbox = { window: {}, console };
    vm.createContext(sandbox);
    vm.runInContext(fs.readFileSync('frontend/js/rps-engine.js', 'utf8'), sandbox);
    const E = sandbox.window.RPSEngine;
    const results = [];
    const check = (name, cond) => results.push([name, !!cond]);

    // 1. Existing Hand Cricket gesture numbers -> RPS moves.
    check('gesture-0-rock', E.moveFromGesture(0) === 'rock');
    check('gesture-2-scissors', E.moveFromGesture(2) === 'scissors');
    check('gesture-5-paper', E.moveFromGesture(5) === 'paper');
    check('gesture-string-number', E.moveFromGesture('2') === 'scissors');
    check('other-gestures-null', [1, 3, 4, 6, 7, 8, 9, 10, -1, 11, 2.5, null, undefined, 'x', NaN]
      .every((g) => E.moveFromGesture(g) === null));

    // 2. Full outcome matrix.
    const expected = {
      'rock:scissors': 'win', 'scissors:paper': 'win', 'paper:rock': 'win',
      'scissors:rock': 'lose', 'paper:scissors': 'lose', 'rock:paper': 'lose',
      'rock:rock': 'draw', 'paper:paper': 'draw', 'scissors:scissors': 'draw',
    };
    check('outcome-matrix', Object.entries(expected).every(([k, v]) => {
      const [p, a] = k.split(':');
      return E.judge(p, a) === v;
    }));
    let threw = false;
    try { E.judge('lizard', 'rock'); } catch (e) { threw = true; }
    check('invalid-move-throws', threw);

    // 3. Fair AI: uniform random, takes only an RNG.
    check('ai-arity-one-rng', E.chooseAiMove.length === 1);
    check('ai-bounds', E.chooseAiMove(() => 0) === 'rock'
      && E.chooseAiMove(() => 0.34) === 'paper'
      && E.chooseAiMove(() => 0.999) === 'scissors'
      && E.chooseAiMove(() => -1) === 'rock'
      && E.chooseAiMove(() => 5) === 'scissors');
    let seed = 123456789;
    const rng = () => { seed = (seed * 1664525 + 1013904223) >>> 0; return seed / 4294967296; };
    const counts = { rock: 0, paper: 0, scissors: 0 };
    for (let i = 0; i < 6000; i += 1) counts[E.chooseAiMove(rng)] += 1;
    check('ai-distribution', Object.values(counts).every((c) => c > 1700 && c < 2300));

    // 4. Match scoring: wins/losses score, draws do not, first to target wins.
    let m = E.createMatch(5);
    check('match-initial', m.playerScore === 0 && m.aiScore === 0 && m.round === 1 && !m.over);
    const afterWin = E.applyRound(m, 'win');
    check('win-scores', afterWin.playerScore === 1 && afterWin.aiScore === 0 && afterWin.round === 2);
    check('immutable', m.playerScore === 0);
    const afterDraw = E.applyRound(afterWin, 'draw');
    check('draw-no-point', afterDraw.playerScore === 1 && afterDraw.aiScore === 0 && afterDraw.round === 3);
    const afterLose = E.applyRound(afterDraw, 'lose');
    check('lose-scores-ai', afterLose.playerScore === 1 && afterLose.aiScore === 1 && afterLose.round === 4);
    let match = E.createMatch(2);
    match = E.applyRound(match, 'win');
    check('not-over-yet', !match.over);
    match = E.applyRound(match, 'win');
    check('player-match-win', match.over && match.winner === 'player' && match.playerScore === 2);
    let aiMatch = E.createMatch(1);
    aiMatch = E.applyRound(aiMatch, 'lose');
    check('ai-match-win', aiMatch.over && aiMatch.winner === 'ai' && aiMatch.aiScore === 1);

    console.log(JSON.stringify(results));
""")


APP_HARNESS = textwrap.dedent("""
    const fs = require('fs');
    const vm = require('vm');
    const results = [];
    const check = (name, cond) => results.push([name, !!cond]);

    function makeClassList() {
      const s = new Set();
      return {
        add: (...c) => c.forEach((x) => s.add(x)),
        remove: (...c) => c.forEach((x) => s.delete(x)),
        toggle: (c, force) => {
          if (force === undefined) { if (s.has(c)) s.delete(c); else s.add(c); }
          else if (force) s.add(c); else s.delete(c);
        },
        contains: (c) => s.has(c),
      };
    }
    function makeEl(id) {
      const listeners = {};
      return {
        id, textContent: '', innerHTML: '', className: '', disabled: false,
        dataset: {}, offsetWidth: 0, children: [], classList: makeClassList(),
        addEventListener(t, fn) { (listeners[t] = listeners[t] || []).push(fn); },
        click() { (listeners.click || []).forEach((fn) => fn({ target: this })); },
        appendChild(child) { this.children.push(child); },
      };
    }

    const ids = ['rpsPhase', 'rpsYouScore', 'rpsCpuScore', 'rpsYouIcon', 'rpsCpuIcon',
      'rpsYouName', 'rpsCpuName', 'rpsYouCard', 'rpsCpuCard', 'rpsResult',
      'rpsMatchBanner', 'rpsMatchText', 'rpsReplay', 'rpsHint', 'rpsCamPanel',
      'btnRpsCamera', 'btnRpsCamBack'];
    const byId = {};
    ids.forEach((id) => { byId[id] = makeEl(id); });

    const buttons = ['rock', 'paper', 'scissors'].map((move) => {
      const b = makeEl('btn-' + move);
      b.dataset.move = move;
      return b;
    });
    const docListeners = {};
    const document = {
      getElementById: (id) => byId[id] || null,
      querySelectorAll: (sel) => (sel === '.rps-btn' ? buttons : []),
      querySelector: (sel) => {
        const m = /^\\.rps-btn\\[data-move="(rock|paper|scissors)"\\]$/.exec(sel);
        return m ? buttons.find((b) => b.dataset.move === m[1]) : null;
      },
      createElement: (tag) => ({ tagName: tag.toUpperCase(), src: '', alt: '' }),
      addEventListener: (t, fn) => { (docListeners[t] = docListeners[t] || []).push(fn); },
    };

    const winListeners = {};
    let randomCalls = 0;
    const randomQueue = [
      0.1, 0.5, 0.9, 0.1, 0.5, 0.9, 0.1, 0.5, 0.9, 0.1, 0.5, 0.9,
    ];
    const fakeMath = Object.create(Math);
    fakeMath.random = () => {
      randomCalls += 1;
      return randomQueue.length ? randomQueue.shift() : 0.5;
    };

    let timers = [];
    let nextTimerId = 1;
    const fakeSetTimeout = (fn, ms) => {
      const id = nextTimerId++;
      timers.push({ id, fn, ms, cleared: false });
      return id;
    };
    const fakeClearTimeout = (id) => {
      const t = timers.find((x) => x.id === id);
      if (t) t.cleared = true;
    };
    function flushNext() {
      const t = timers.find((x) => !x.cleared);
      if (!t) throw new Error('expected a pending timer');
      t.cleared = true;
      t.fn();
    }

    const cam = {
      active: false,
      startCalls: [],
      stopCalls: 0,
      enabled: [],
      start(opts) { this.startCalls.push(opts); this.active = true; return Promise.resolve(); },
      stop() { this.stopCalls += 1; this.active = false; },
      setInputEnabled(v) { this.enabled.push(v); },
      isActive() { return this.active; },
    };

    const sandbox = {
      window: {
        addEventListener(t, fn) { (winListeners[t] = winListeners[t] || []).push(fn); },
        HCCamera: cam,
      },
      document,
      console,
      Math: fakeMath,
      setTimeout: fakeSetTimeout,
      clearTimeout: fakeClearTimeout,
    };
    sandbox.window.document = document;
    vm.createContext(sandbox);
    vm.runInContext(fs.readFileSync('frontend/js/rps-engine.js', 'utf8'), sandbox);
    vm.runInContext(fs.readFileSync('frontend/js/rps-app.js', 'utf8'), sandbox);

    const fire = (target, type, ev) => (target[type] || []).forEach((fn) => fn(ev || {}));
    const clickMove = (move) => buttons.find((b) => b.dataset.move === move).click();
    const camOpts = () => cam.startCalls[cam.startCalls.length - 1];

    (async () => {
      // Start the page.
      fire(docListeners, 'DOMContentLoaded');
      await Promise.resolve();

      check('initial-ai-committed-first', randomCalls === 1);
      check('camera-not-started-initially', cam.startCalls.length === 0 && !cam.active);
      check('initial-round', byId.rpsPhase.textContent === 'ROUND 1'
        && byId.rpsYouScore.textContent === '0' && byId.rpsCpuScore.textContent === '0');
      check('initial-buttons-enabled', buttons.every((b) => !b.disabled));

      // Round 1: AI committed rock (0.1); player clicks Paper -> win.
      clickMove('paper');
      check('ai-not-rerolled-on-click', randomCalls === 1);
      check('locked-after-move', buttons.every((b) => b.disabled));
      check('player-move-shown', byId.rpsYouName.textContent === 'PAPER');
      check('ai-hidden-before-reveal', byId.rpsCpuName.textContent === 'WAITING');
      flushNext();
      check('round1-win', byId.rpsResult.textContent === 'YOU WIN THE ROUND'
        && byId.rpsResult.className.includes('win'));
      check('round1-score', byId.rpsYouScore.textContent === '1' && byId.rpsCpuScore.textContent === '0');
      flushNext();

      // Round 2: AI committed paper (0.5); player clicks Rock -> lose.
      check('round2-started', byId.rpsPhase.textContent === 'ROUND 2' && randomCalls === 2
        && buttons.every((b) => !b.disabled));
      clickMove('rock');
      check('round2-no-reroll', randomCalls === 2);
      flushNext();
      check('round2-lose', byId.rpsResult.textContent === 'AI WINS THE ROUND'
        && byId.rpsResult.className.includes('lose'));
      check('round2-score', byId.rpsYouScore.textContent === '1' && byId.rpsCpuScore.textContent === '1');
      flushNext();

      // Round 3: AI committed scissors (0.9); player clicks Scissors -> draw.
      check('round3-started', byId.rpsPhase.textContent === 'ROUND 3' && randomCalls === 3);
      clickMove('scissors');
      flushNext();
      check('round3-draw', byId.rpsResult.textContent === 'DRAW — NO POINT'
        && byId.rpsResult.className.includes('draw'));
      check('draw-no-score', byId.rpsYouScore.textContent === '1' && byId.rpsCpuScore.textContent === '1');
      flushNext();

      // Round 4: camera is optional and only starts on activation.
      check('round4-started', byId.rpsPhase.textContent === 'ROUND 4' && randomCalls === 4);
      check('still-no-camera-before-activation', cam.startCalls.length === 0);
      byId.btnRpsCamera.click();
      await Promise.resolve();
      check('camera-start-only-after-click', cam.startCalls.length === 1 && cam.active);
      check('camera-panel-open', !byId.rpsCamPanel.classList.contains('hidden')
        && byId.btnRpsCamera.classList.contains('hidden'));
      check('camera-gate-accepting', camOpts().isAccepting() === true);
      check('camera-sink-wired', camOpts().sink && typeof camOpts().sink.provide === 'function');

      // Round 4 AI committed rock (0.1); gesture 2 = Scissors -> lose.
      camOpts().sink.provide(2);
      check('camera-gesture-2-scissors', byId.rpsYouName.textContent === 'SCISSORS');
      check('camera-move-no-reroll', randomCalls === 4);
      flushNext();
      check('round4-camera-lose', byId.rpsResult.textContent === 'AI WINS THE ROUND'
        && byId.rpsCpuName.textContent === 'ROCK');
      check('round4-score', byId.rpsYouScore.textContent === '1' && byId.rpsCpuScore.textContent === '2');
      flushNext();

      // Round 5: unsupported gesture shows hint, does not score or lock buttons.
      check('round5-started', byId.rpsPhase.textContent === 'ROUND 5' && randomCalls === 5);
      camOpts().sink.provide(3);
      check('unsupported-gesture-hint', !byId.rpsHint.classList.contains('hidden'));
      check('unsupported-gesture-no-score', byId.rpsYouScore.textContent === '1'
        && byId.rpsCpuScore.textContent === '2' && !buttons.some((b) => b.disabled));

      // Round 5 AI committed paper (0.5); gesture 0 = Rock -> lose.
      camOpts().sink.provide(0);
      check('camera-gesture-0-rock', byId.rpsYouName.textContent === 'ROCK');
      check('hint-hidden-on-valid', byId.rpsHint.classList.contains('hidden'));
      flushNext();
      check('round5-score', byId.rpsYouScore.textContent === '1' && byId.rpsCpuScore.textContent === '3');
      flushNext();

      // Round 6: AI scissors (0.9); gesture 5 = Paper -> lose.
      camOpts().sink.provide(5);
      check('camera-gesture-5-paper', byId.rpsYouName.textContent === 'PAPER');
      flushNext();
      check('round6-score', byId.rpsYouScore.textContent === '1' && byId.rpsCpuScore.textContent === '4');
      flushNext();

      // Rounds 7-10: player wins with Paper/Rock/Paper to reach 5.
      camOpts().sink.provide(5); flushNext(); flushNext(); // round 7 rock -> paper wins
      check('round7-score', byId.rpsYouScore.textContent === '2');
      camOpts().sink.provide(2); flushNext(); flushNext(); // round 8 paper -> scissors wins
      check('round8-score', byId.rpsYouScore.textContent === '3');
      camOpts().sink.provide(0); flushNext(); flushNext(); // round 9 scissors -> rock wins
      check('round9-score', byId.rpsYouScore.textContent === '4');
      camOpts().sink.provide(5); flushNext(); // round 10 rock -> paper wins match
      check('match-over-player-win', byId.rpsMatchText.textContent === 'YOU WIN THE MATCH'
        && !byId.rpsMatchBanner.classList.contains('hidden')
        && byId.rpsPhase.textContent === 'MATCH OVER');
      check('match-over-locks', buttons.every((b) => b.disabled) && !camOpts().isAccepting());
      check('match-over-disables-camera-input', cam.enabled[cam.enabled.length - 1] === false);

      // Replay resets scores, keeps camera mode available, starts fresh round.
      const beforeReplayRandoms = randomCalls;
      byId.rpsReplay.click();
      check('replay-resets', byId.rpsYouScore.textContent === '0' && byId.rpsCpuScore.textContent === '0'
        && byId.rpsPhase.textContent === 'ROUND 1' && byId.rpsMatchBanner.classList.contains('hidden'));
      check('replay-commits-new-ai', randomCalls === beforeReplayRandoms + 1);
      check('replay-buttons-enabled', buttons.every((b) => !b.disabled));
      check('replay-reenables-camera-input', cam.enabled[cam.enabled.length - 1] === true);

      // Leaving the page stops camera resources.
      const stopsBefore = cam.stopCalls;
      fire(winListeners, 'pagehide');
      check('pagehide-stops-camera', cam.stopCalls === stopsBefore + 1 && !cam.active);

      // Back/forward cache restore recovers cleanly without stale camera.
      byId.rpsCamPanel.classList.remove('hidden');
      cam.active = true;
      fire(winListeners, 'pageshow', { persisted: true });
      check('bfcache-restore-closes-camera', cam.stopCalls >= stopsBefore + 2
        && byId.rpsCamPanel.classList.contains('hidden')
        && !byId.btnRpsCamera.classList.contains('hidden'));
      check('bfcache-restore-round-playable', byId.rpsPhase.textContent === 'ROUND 1'
        && buttons.every((b) => !b.disabled));

      console.log(JSON.stringify(results));
    })().catch((err) => { console.error(err); process.exit(1); });
""")


def _run_node(harness: str) -> None:
    proc = subprocess.run(
        ["node", "-e", harness],
        cwd=str(REPO_ROOT),
        capture_output=True, text=True, timeout=60,
    )
    assert proc.returncode == 0, f"node harness failed:\n{proc.stderr}\n{proc.stdout}"
    results = json.loads(proc.stdout.strip().splitlines()[-1])
    failed = [name for name, ok in results if not ok]
    assert not failed, f"failures: {failed}"
    assert len(results) > 0


def test_rps_engine_rules_and_fair_ai():
    _run_node(ENGINE_HARNESS)


def test_rps_app_flow_buttons_camera_scores_replay_cleanup():
    _run_node(APP_HARNESS)


def test_landing_and_game_pages_wiring():
    frontend = REPO_ROOT / "frontend"
    landing = (frontend / "landing.html").read_text(encoding="utf-8")
    cricket = (frontend / "index.html").read_text(encoding="utf-8")
    rps = (frontend / "rps.html").read_text(encoding="utf-8")

    # Landing page offers both games.
    assert 'href="index.html"' in landing
    assert 'href="rps.html"' in landing
    assert "HAND CRICKET" in landing and "ROCK PAPER SCISSORS" in landing
    assert "css/platform.css" in landing
    # Landing does not load any game/camera scripts.
    assert "<script" not in landing

    # Hand Cricket keeps its existing scripts, adds only the All Games link.
    for script in ("input-provider.js", "ai-engine.js", "game.js", "ui.js",
                   "gesture-spec.js", "hand-gestures.js", "camera-input.js", "app.js"):
        assert f'src="js/{script}"' in cricket
    assert 'class="site-back" href="landing.html"' in cricket
    assert 'class="site-back" href="landing.html"' in rps
    assert "Developed by Sri mokshith Sai" in cricket

    # RPS reuses shared MediaPipe pipeline, not Hand Cricket game scripts.
    for script in ("gesture-spec.js", "hand-gestures.js", "camera-input.js",
                   "rps-engine.js", "rps-app.js"):
        assert f'src="js/{script}"' in rps
    for script in ("app.js", "game.js", "ai-engine.js", "input-provider.js"):
        assert f'src="js/{script}"' not in rps
    # Camera DOM contract required by camera-input.js.
    for dom_id in ("camVideo", "camOverlay", "camError", "camHandStatus",
                   "camGestureStatus", "camConfirmStatus", "camConfirmFill"):
        assert f'id="{dom_id}"' in rps
    for move in ("rock", "paper", "scissors"):
        assert f'data-move="{move}"' in rps
    # Camera is not requested by script tags/init; RPS only loads the shared
    # pipeline lazily inside HCCamera.start().
    assert "getUserMedia" not in rps


def test_flask_routes_serve_landing_and_games():
    from backend.app import create_app

    client = create_app().test_client()
    landing = client.get("/")
    assert landing.status_code == 200
    assert b"game-grid" in landing.data and b"landing.html" not in landing.data[:200]

    cricket = client.get("/index.html")
    assert cricket.status_code == 200
    assert b"<title>HAND CRICKET</title>" in cricket.data

    rps = client.get("/rps.html")
    assert rps.status_code == 200
    assert b"ROCK PAPER SCISSORS" in rps.data

    assert client.get("/landing.html").status_code == 200
    assert client.get("/css/platform.css").status_code == 200
    assert client.get("/js/rps-engine.js").status_code == 200
    assert client.get("/assets/rps/rock.svg").status_code == 200
