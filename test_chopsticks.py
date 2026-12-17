"""Tests for Hand Chopsticks: rules engine, strict gesture validation,
shared camera pipeline strict mode, UI flow, and static/Flask wiring."""
import json
import re
import subprocess
import textwrap
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent


SYNTH_HAND_JS = r"""
    // Deterministic 21-landmark synthetic hands matching HCSpec geometry.
    function makeHand(open) {
      const L = new Array(21);
      const P = (x, y, z) => ({ x, y, z: z || 0 });
      L[0] = P(0, 0, 0); // wrist
      L[5] = P(-0.35, -0.9, 0);
      L[9] = P(0, -1, 0);
      L[13] = P(0.3, -0.9, 0);
      L[17] = P(0.55, -0.78, 0);
      function setFinger(mcpIdx, mcp, isOpen, openPts, foldPts) {
        const pts = isOpen ? openPts : foldPts;
        L[mcpIdx] = mcp;
        L[mcpIdx + 1] = pts[0];
        L[mcpIdx + 2] = pts[1];
        L[mcpIdx + 3] = pts[2];
      }
      setFinger(5, L[5], !!open.index,
        [P(-0.35, -1.15), P(-0.35, -1.38), P(-0.35, -1.58)],
        [P(-0.35, -1.12), P(-0.35, -0.95), P(-0.35, -0.82)]);
      setFinger(9, L[9], !!open.middle,
        [P(0, -1.26), P(0, -1.5), P(0, -1.72)],
        [P(0, -1.22), P(0, -1.05), P(0, -0.92)]);
      setFinger(13, L[13], !!open.ring,
        [P(0.3, -1.15), P(0.3, -1.38), P(0.3, -1.58)],
        [P(0.3, -1.12), P(0.3, -0.95), P(0.3, -0.82)]);
      setFinger(17, L[17], !!open.pinky,
        [P(0.58, -1.02), P(0.6, -1.25), P(0.62, -1.45)],
        [P(0.55, -1.0), P(0.55, -0.86), P(0.55, -0.76)]);
      if (open.thumb) {
        L[1] = P(-0.2, -0.25, 0);
        L[2] = P(-0.45, -0.3, 0);
        L[3] = P(-0.7, -0.38, 0);
        L[4] = P(-0.95, -0.46, 0);
      } else {
        L[1] = P(-0.22, -0.3, 0);
        L[2] = P(-0.38, -0.42, 0);
        L[3] = P(-0.28, -0.55, 0);
        L[4] = P(-0.12, -0.62, 0);
      }
      return L;
    }
"""


ENGINE_HARNESS = textwrap.dedent(r"""
    const fs = require('fs');
    const vm = require('vm');
    const sandbox = { window: {}, console };
    vm.createContext(sandbox);
    vm.runInContext(fs.readFileSync('frontend/js/chopsticks-engine.js', 'utf8'), sandbox);
    const E = sandbox.window.HCChopsticksEngine;
    const results = [];
    const check = (name, cond) => results.push([name, !!cond]);

    const g = E.createGame();
    check('initial-state', g.turn === 'p1' && g.phase === 'select-attack'
      && g.selectedAttack === null && g.winner === null
      && g.history.length === 0 && g.moveNumber === 0);
    check('constants', E.PLAYERS.join(',') === 'p1,p2' && E.HAND_COUNT === 2 && E.ELIMINATE_AT === 5);
    check('initial-hands', g.hands.p1.every((h) => h.count === 1 && h.active)
      && g.hands.p2.every((h) => h.count === 1 && h.active));
    check('other-player', E.otherPlayer('p1') === 'p2' && E.otherPlayer('p2') === 'p1'
      && E.otherPlayer('x') === null);
    check('active-hands-initial', JSON.stringify(E.activeHands(g, 'p1')) === '[0,1]');

    // Invalid attacker indexes never change state.
    for (const bad of [-1, 2, 3, '0', null, undefined, 1.5, NaN]) {
      const r = E.selectAttacker(g, bad);
      check('bad-attacker-' + String(bad), !r.ok && r.reason === 'invalid-hand');
    }
    check('target-without-attacker', !E.selectTarget(g, 0).ok
      && E.selectTarget(g, 0).reason === 'no-attacker');
    check('cancel-wrong-phase', !E.cancelSelection(g).ok
      && E.cancelSelection(g).reason === 'wrong-phase');

    const sel = E.selectAttacker(g, 0);
    check('select-attacker', sel.ok && sel.state.phase === 'select-target'
      && sel.state.selectedAttack === 0 && sel.state.turn === 'p1');
    check('select-immutable', g.phase === 'select-attack' && g.selectedAttack === null);
    check('select-attacker-wrong-phase', !E.selectAttacker(sel.state, 1).ok
      && E.selectAttacker(sel.state, 1).reason === 'wrong-phase');
    const cancel = E.cancelSelection(sel.state);
    check('cancel-selection', cancel.ok && cancel.state.phase === 'select-attack'
      && cancel.state.selectedAttack === null);

    // Normal move: immutability, addition, turn switch, history.
    const m1 = E.applyMove(g, 0, 0);
    check('move1-state', m1.ok && m1.state.hands.p2[0].count === 2
      && m1.state.hands.p2[0].active && m1.state.turn === 'p2'
      && m1.state.phase === 'select-attack' && m1.state.moveNumber === 1
      && m1.state.history.length === 1);
    check('move1-outcome', m1.outcome.attackerPlayer === 'p1'
      && m1.outcome.defenderPlayer === 'p2' && m1.outcome.attackerHand === 0
      && m1.outcome.attackerCount === 1 && m1.outcome.targetHand === 0
      && m1.outcome.targetBefore === 1 && m1.outcome.targetAfter === 2
      && !m1.outcome.eliminated && m1.outcome.winner === null);
    check('move1-immutable', g.hands.p2[0].count === 1 && g.turn === 'p1'
      && g.history.length === 0);

    // Full Player 1 win path with an eliminated hand.
    let s = E.applyMove(g, 0, 0).state; // p1 H1 -> p2 H1: p2 (2,1)
    s = E.applyMove(s, 0, 0).state;     // p2 H1(2) -> p1 H1: p1 (3,1)
    s = E.applyMove(s, 0, 0).state;     // p1 H1(3) -> p2 H1: p2 (5 elim,1)
    check('elimination-state', s.hands.p2[0].count === 5
      && s.hands.p2[0].active === false && s.hands.p2[1].active === true
      && s.turn === 'p2' && JSON.stringify(E.activeHands(s, 'p2')) === '[1]');
    check('eliminated-attacker-rejected', !E.selectAttacker(s, 0).ok
      && E.selectAttacker(s, 0).reason === 'inactive-hand');

    const sel2 = E.selectAttacker(s, 1);
    check('select-active-p2', sel2.ok && sel2.state.selectedAttack === 1);
    for (const badTarget of [-1, 2, '0', null, undefined, 1.5, NaN]) {
      const r = E.selectTarget(sel2.state, badTarget);
      check('bad-target-' + String(badTarget), !r.ok && r.reason === 'invalid-hand');
    }

    const m4 = E.selectTarget(sel2.state, 0); // p2 H2(1) -> p1 H1: p1 (4,1)
    check('move4', m4.ok && m4.state.hands.p1[0].count === 4
      && m4.state.hands.p1[0].active && m4.state.turn === 'p1'
      && m4.state.moveNumber === 4);

    const selWin = E.selectAttacker(m4.state, 0);
    check('eliminated-target-rejected-now', !E.selectTarget(selWin.state, 0).ok
      && E.selectTarget(selWin.state, 0).reason === 'inactive-hand');

    const m5 = E.selectTarget(selWin.state, 1); // p1 H1(4) -> p2 H2(1): elim, win
    check('p1-win', m5.ok && m5.outcome.eliminated && m5.outcome.winner === 'p1'
      && m5.state.winner === 'p1' && m5.state.phase === 'over'
      && m5.state.selectedAttack === null);
    check('p1-win-both-eliminated', m5.state.hands.p2.every((h) => !h.active)
      && m5.state.hands.p2[1].count === 5 && m5.state.history.length === 5
      && m5.state.history[4].eliminated);
    check('game-over-rejects', !E.selectAttacker(m5.state, 0).ok
      && E.selectAttacker(m5.state, 0).reason === 'game-over'
      && !E.cancelSelection(m5.state).ok && !E.selectTarget(m5.state, 0).ok
      && !E.applyMove(m5.state, 0, 0).ok);

    // Full Player 2 win path (symmetric winner support).
    let p2g = E.createGame();
    const seq = [[0, 0], [0, 0], [1, 0], [0, 0], [1, 0], [0, 1]];
    let seqOk = true;
    for (const [a, t] of seq) {
      const r = E.applyMove(p2g, a, t);
      if (!r.ok) { seqOk = false; break; }
      p2g = r.state;
    }
    check('p2-sequence-ok', seqOk);
    check('p2-win', p2g.winner === 'p2' && p2g.phase === 'over'
      && p2g.hands.p1.every((h) => !h.active)
      && p2g.hands.p1[0].count === 6 && p2g.hands.p1[1].count === 5
      && p2g.history.length === 6);

    console.log(JSON.stringify(results));
""")


VALIDATOR_HARNESS = SYNTH_HAND_JS + textwrap.dedent(r"""
    const fs = require('fs');
    const vm = require('vm');
    const sandbox = { window: {}, console };
    vm.createContext(sandbox);
    vm.runInContext(fs.readFileSync('frontend/js/gesture-spec.js', 'utf8'), sandbox);
    vm.runInContext(fs.readFileSync('frontend/js/hand-gestures.js', 'utf8'), sandbox);
    vm.runInContext(fs.readFileSync('frontend/js/chopsticks-gesture.js', 'utf8'), sandbox);
    const G = sandbox.window.HCGestures;
    const V = sandbox.window.HCChopsticksGesture;
    const results = [];
    const check = (name, cond) => results.push([name, !!cond]);

    const EXACT = 'Invalid Hand Gesture. Please show a clear hand.';
    check('invalid-message-exact', V.INVALID_MESSAGE === EXACT);
    check('allowed-values', JSON.stringify(V.ALLOWED) === '[1,2]');

    const H1 = makeHand({ index: true });
    const H2 = makeHand({ index: true, middle: true });
    check('synthetic-1-classifies', G.classifyLandmarks(H1) === 1);
    check('synthetic-2-classifies', G.classifyLandmarks(H2) === 2);

    const v1 = V.validate(H1, 1);
    check('gesture-1-accepted', v1.ok && v1.value === 1 && v1.extended === 1
      && JSON.stringify(v1.fingers) === '[false,true,false,false,false]');
    const v2 = V.validate(H2, 1);
    check('gesture-2-accepted', v2.ok && v2.value === 2 && v2.extended === 2
      && JSON.stringify(v2.fingers) === '[false,true,true,false,false]');

    // Every other 0-10 gesture is rejected, never guessed.
    const gestureSpecs = {
      0: {},
      3: { index: true, middle: true, ring: true },
      4: { index: true, middle: true, ring: true, pinky: true },
      5: { thumb: true, index: true, middle: true, ring: true, pinky: true },
      6: { thumb: true },
      7: { thumb: true, index: true },
      8: { thumb: true, index: true, middle: true },
      9: { thumb: true, pinky: true },
      10: { thumb: true, index: true, pinky: true },
    };
    for (const [n, spec] of Object.entries(gestureSpecs)) {
      const lm = makeHand(spec);
      check('synthetic-' + n + '-classifies', G.classifyLandmarks(lm) === Number(n));
      const r = V.validate(lm, 1);
      check('gesture-' + n + '-rejected', !r.ok && r.message === EXACT);
    }
    check('gesture-3-extra-fingers', V.validate(makeHand(gestureSpecs[3]), 1).reason === 'extra-fingers');
    check('gesture-4-extra-fingers', V.validate(makeHand(gestureSpecs[4]), 1).reason === 'extra-fingers');
    check('gesture-5-extra-fingers', V.validate(makeHand(gestureSpecs[5]), 1).reason === 'extra-fingers');
    check('gesture-8-extra-fingers', V.validate(makeHand(gestureSpecs[8]), 1).reason === 'extra-fingers');
    check('gesture-10-extra-fingers', V.validate(makeHand(gestureSpecs[10]), 1).reason === 'extra-fingers');

    // Extra / wrong finger combinations: same count but wrong fingers.
    const wrongCombos = [
      { index: true, ring: true },
      { index: true, pinky: true },
      { index: true, middle: true, pinky: true },
      { middle: true, ring: true },
    ];
    for (const spec of wrongCombos) {
      const r = V.validate(makeHand(spec), 1);
      check('wrong-combo-' + Object.keys(spec).join('-') + '-rejected', !r.ok && r.message === EXACT);
    }

    // Extra finger added to valid 1 or 2 is never promoted into a valid read.
    check('one-plus-ring-rejected', !V.validate(makeHand({ index: true, ring: true }), 1).ok);
    check('one-plus-thumb-rejected', !V.validate(makeHand({ thumb: true, index: true }), 1).ok);
    check('two-plus-ring-rejected', !V.validate(makeHand({ index: true, middle: true, ring: true }), 1).ok);
    check('two-plus-pinky-rejected', !V.validate(makeHand({ index: true, middle: true, pinky: true }), 1).ok);

    // Partially folded / ambiguous fingers and thumb are rejected.
    const ambIndex = makeHand({ index: true });
    ambIndex[6] = { x: -0.35, y: -1.15, z: 0 };
    ambIndex[7] = { x: -0.05, y: -1.15, z: 0 };
    ambIndex[8] = { x: 0.25, y: -1.1, z: 0 };
    const rAmbIndex = V.validate(ambIndex, 1);
    check('ambiguous-index-rejected', !rAmbIndex.ok && rAmbIndex.reason === 'ambiguous-finger'
      && rAmbIndex.message === EXACT);

    const ambThumb = makeHand({ index: true });
    ambThumb[1] = { x: 0, y: -0.55, z: 0 };
    ambThumb[2] = { x: -0.1, y: -0.4667, z: 0 };
    ambThumb[3] = { x: -0.2, y: -0.3833, z: 0 };
    ambThumb[4] = { x: -0.3, y: -0.3, z: 0 };
    const rAmbThumb = V.validate(ambThumb, 1);
    check('ambiguous-thumb-rejected', !rAmbThumb.ok && rAmbThumb.reason === 'ambiguous-thumb'
      && rAmbThumb.message === EXACT);

    // Multiple detected hands are always rejected, even if each is valid.
    const multi = V.validate(H1, 2);
    check('multiple-hands-rejected', !multi.ok && multi.reason === 'multiple-hands'
      && multi.message === EXACT);
    check('multiple-hands-3-rejected', V.validate(H1, 3).reason === 'multiple-hands');
    check('zero-hands-rejected', V.validate(H1, 0).reason === 'no-hand');

    // Missing / malformed landmarks are rejected.
    check('null-landmarks-rejected', !V.validate(null, 1).ok && V.validate(null, 1).reason === 'landmarks');
    check('short-landmarks-rejected', V.validate(H1.slice(0, 20), 1).reason === 'landmarks');
    const nanHand = H1.map((p) => ({ x: p.x, y: p.y, z: p.z }));
    nanHand[8] = { x: NaN, y: 0, z: 0 };
    check('nan-landmarks-rejected', V.validate(nanHand, 1).reason === 'landmarks');
    check('zero-palm-rejected', V.validate(new Array(21).fill({ x: 0, y: 0, z: 0 }), 1).reason === 'landmarks');

    // Cross-check against the existing classifier is strict.
    const origClassify = G.classifyLandmarks;
    G.classifyLandmarks = () => 9;
    const mismatch = V.validate(H1, 1);
    check('classifier-mismatch-rejected', !mismatch.ok && mismatch.reason === 'classifier-mismatch'
      && mismatch.message === EXACT);
    G.classifyLandmarks = origClassify;

    console.log(JSON.stringify(results));
""")


CAMERA_HARNESS = SYNTH_HAND_JS + textwrap.dedent(r"""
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
    function makeEl(id, extra) {
      return Object.assign({
        id, textContent: '', innerHTML: '', className: '', disabled: false,
        dataset: {}, children: [], classList: makeClassList(), style: {},
        clientWidth: 640, clientHeight: 480, width: 640, height: 480,
        addEventListener() {},
        appendChild() {},
        setAttribute() {},
        getContext() {
          return {
            clearRect() {}, beginPath() {}, moveTo() {}, lineTo() {},
            stroke() {}, arc() {}, fill() {},
            set lineWidth(v) {}, set strokeStyle(v) {}, set fillStyle(v) {},
          };
        },
      }, extra || {});
    }

    const byId = {};
    ['camVideo', 'camOverlay', 'camError', 'camHandStatus', 'camGestureStatus',
      'camConfirmStatus', 'camConfirmFill', 'chopInvalid'].forEach((id) => {
      byId[id] = makeEl(id);
    });
    byId.camVideo.srcObject = null;
    byId.camVideo.readyState = 2;
    byId.camVideo.videoWidth = 640;
    byId.camVideo.videoHeight = 480;
    byId.camVideo.play = () => Promise.resolve();

    const document = {
      getElementById: (id) => byId[id] || null,
      createElement: (tag) => makeEl(tag),
      addEventListener() {},
      head: { appendChild() {} },
    };

    let handsOptions = null;
    let handsResults = null;
    let handsClosed = 0;
    function FakeHands() {
      this.setOptions = (o) => { handsOptions = o; };
      this.onResults = (fn) => { handsResults = fn; };
      this.send = () => Promise.resolve();
      this.close = () => { handsClosed += 1; };
    }

    let gumCalls = 0;
    let trackStops = 0;
    const stream = { getTracks: () => [{ stop: () => { trackStops += 1; } }] };
    let rafId = 0;
    const rafCallbacks = {};
    const sandbox = {
      window: {},
      document,
      console,
      navigator: {
        mediaDevices: {
          getUserMedia: () => { gumCalls += 1; return Promise.resolve(stream); },
        },
      },
      requestAnimationFrame: (fn) => { rafId += 1; rafCallbacks[rafId] = fn; return rafId; },
      cancelAnimationFrame: (id) => { delete rafCallbacks[id]; },
      setTimeout,
      clearTimeout,
    };
    sandbox.window.Hands = FakeHands;
    sandbox.window.addEventListener = () => {};
    vm.createContext(sandbox);
    vm.runInContext(fs.readFileSync('frontend/js/gesture-spec.js', 'utf8'), sandbox);
    vm.runInContext(fs.readFileSync('frontend/js/hand-gestures.js', 'utf8'), sandbox);
    vm.runInContext(fs.readFileSync('frontend/js/camera-input.js', 'utf8'), sandbox);
    vm.runInContext(fs.readFileSync('frontend/js/chopsticks-gesture.js', 'utf8'), sandbox);
    const cam = sandbox.window.HCCamera;
    const V = sandbox.window.HCChopsticksGesture;

    const H1 = makeHand({ index: true });
    const H2 = makeHand({ index: true, middle: true });
    const H3 = makeHand({ index: true, middle: true, ring: true });
    function frame(list) { handsResults({ multiHandLandmarks: list }); }

    (async () => {
      const provided = [];
      const invalid = [];
      let accepting = true;

      check('inactive-before-start', !cam.isActive() && gumCalls === 0);

      await cam.start({
        sink: { provide: (v) => provided.push(v) },
        isAccepting: () => accepting,
        strict: true,
        maxHands: 2,
        validate: (lm, hc) => V.validate(lm, hc),
        onInvalid: (r) => invalid.push(r),
      });
      check('started-with-two-hand-tracking', cam.isActive() && gumCalls === 1
        && handsOptions && handsOptions.maxNumHands === 2);

      // Multiple hands rejected before any gesture read.
      frame([H1, H1]);
      check('multiple-hands-rejected', provided.length === 0
        && invalid[invalid.length - 1] === 'multiple-hands');

      // Invalid extra-finger gesture rejected.
      frame([H3]);
      check('extra-fingers-rejected', provided.length === 0
        && invalid[invalid.length - 1] === 'extra-fingers');

      // Stable gesture 1: 3 frames not enough, 4th confirms once.
      frame([H1]); frame([H1]); frame([H1]);
      check('no-confirm-before-4', provided.length === 0
        && invalid[invalid.length - 1] === null);
      frame([H1]);
      check('confirm-1-after-4', provided.length === 1 && provided[0] === 1);

      // Input locked while the same gesture is held.
      for (let i = 0; i < 5; i += 1) frame([H1]);
      check('locked-same-gesture', provided.length === 1);

      // Changing to gesture 2 requires its own stable streak.
      frame([H2]); frame([H2]); frame([H2]);
      check('changed-gesture-needs-4', provided.length === 1);
      frame([H2]);
      check('confirm-2-after-change', provided.length === 2 && provided[1] === 2);

      // Release requires absentToRelease (4) empty frames, then re-arms.
      frame([]); frame([]); frame([]);
      check('release-not-yet', provided.length === 2);
      frame([]);
      frame([H1]); frame([H1]); frame([H1]);
      check('rearmed-no-confirm-yet', provided.length === 2);
      frame([H1]);
      check('reconfirm-1', provided.length === 3 && provided[2] === 1);

      // isAccepting gate blocks confirmation.
      accepting = false;
      frame([H2]); frame([H2]); frame([H2]); frame([H2]);
      check('isAccepting-false-blocks', provided.length === 3);
      accepting = true;
      frame([H2]); frame([H2]); frame([H2]);
      check('gate-reopen-needs-stable', provided.length === 3);
      frame([H2]);
      check('gate-reopen-confirms', provided.length === 4 && provided[3] === 2);

      // An invalid frame breaks the stability streak.
      frame([H1]); frame([H1]); frame([H1]); frame([H3]);
      frame([H1]); frame([H1]); frame([H1]);
      check('invalid-resets-streak', provided.length === 4);
      frame([H1]);
      check('confirm-after-invalid-reset', provided.length === 5 && provided[4] === 1);

      cam.stop();
      check('stop-cleanup', !cam.isActive() && trackStops >= 1 && handsClosed >= 1);

      // Default (Hand Cricket / RPS) mode is preserved: one hand, same sink.
      provided.length = 0;
      await cam.start({
        sink: { provide: (v) => provided.push(v) },
        isAccepting: () => true,
      });
      check('default-max-hands-1', handsOptions.maxNumHands === 1);
      frame([H1]); frame([H1]); frame([H1]);
      check('default-no-confirm-yet', provided.length === 0);
      frame([H1]);
      check('default-confirm-1', provided.length === 1 && provided[0] === 1);
      cam.stop();

      console.log(JSON.stringify(results));
    })().catch((e) => { console.error(e); process.exit(1); });
""")


LANDING_HARNESS = textwrap.dedent(r"""
    const fs = require('fs');
    const vm = require('vm');
    const results = [];
    const check = (name, cond) => results.push([name, !!cond]);

    function makeClassList(initial) {
      const s = new Set(initial || []);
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
    const document = { activeElement: null, _listeners: {} };
    function makeEl(id, initialClasses) {
      const listeners = {};
      const el = {
        id,
        href: '',
        classList: makeClassList(initialClasses),
        addEventListener(t, fn) { (listeners[t] = listeners[t] || []).push(fn); },
        focus() { document.activeElement = el; },
        dispatch(t, ev) { (listeners[t] || []).forEach((fn) => fn(ev)); },
      };
      return el;
    }
    const card = makeEl('chop-card', ['game-card', 'chop-card']);
    card.href = 'chopsticks.html';
    const gate = makeEl('chopWarning', ['chop-warning-backdrop', 'hidden']);
    const backBtn = makeEl('chopWarningBack', ['chop-warning-back']);
    const continueBtn = makeEl('chopWarningContinue', ['chop-warning-continue']);
    continueBtn.href = 'chopsticks.html';
    const byId = { chopWarning: gate, chopWarningBack: backBtn, chopWarningContinue: continueBtn };
    document.querySelector = (sel) => (sel === '.chop-card' ? card : null);
    document.getElementById = (id) => byId[id] || null;
    document.addEventListener = (t, fn) => {
      (document._listeners[t] = document._listeners[t] || []).push(fn);
    };
    document.activeElement = card;

    const sandbox = { window: {}, document, console };
    vm.createContext(sandbox);
    vm.runInContext(fs.readFileSync('frontend/js/landing.js', 'utf8'), sandbox);

    function key(k, shiftKey) {
      const ev = { key: k, shiftKey: !!shiftKey, prevented: false, preventDefault() { this.prevented = true; } };
      (document._listeners.keydown || []).forEach((fn) => fn(ev));
      return ev;
    }
    function clickCard() {
      const ev = { prevented: false, preventDefault() { this.prevented = true; } };
      card.dispatch('click', ev);
      return ev;
    }

    check('gate-starts-hidden', gate.classList.contains('hidden'));
    const ev1 = clickCard();
    check('card-click-opens-gate-and-blocks-navigation',
      ev1.prevented === true && !gate.classList.contains('hidden')
      && document.activeElement === continueBtn);
    check('continue-link-points-to-game', continueBtn.href === 'chopsticks.html'
      && card.href === 'chopsticks.html');
    // Focus trap keeps keyboard focus inside the dialog.
    const tabEv = key('Tab', false);
    check('focus-trap-forward', tabEv.prevented && document.activeElement === backBtn);
    const shiftTabEv = key('Tab', true);
    check('focus-trap-backward', shiftTabEv.prevented && document.activeElement === continueBtn);
    // Go Back closes and restores focus.
    backBtn.dispatch('click', {});
    check('back-closes-gate-and-restores-focus',
      gate.classList.contains('hidden') && document.activeElement === card);
    // Escape closes.
    clickCard();
    const escEv = key('Escape', false);
    check('escape-closes-gate', escEv.prevented && gate.classList.contains('hidden'));
    // Clicking the backdrop closes; clicking inside does not.
    clickCard();
    gate.dispatch('click', { target: backBtn });
    check('inside-click-keeps-gate-open', !gate.classList.contains('hidden'));
    gate.dispatch('click', { target: gate });
    check('backdrop-click-closes-gate', gate.classList.contains('hidden'));

    console.log(JSON.stringify(results));
""")

APP_HARNESS = textwrap.dedent(r"""
    const fs = require('fs');
    const vm = require('vm');
    const results = [];
    const check = (name, cond) => results.push([name, !!cond]);

    function makeClassList(initial) {
      const s = new Set(initial || []);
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
    function makeEl(id, initialClasses) {
      const listeners = {};
      const el = {
        id, textContent: '', className: '', disabled: false, dataset: {}, children: [],
        classList: makeClassList(initialClasses), attrs: {},
        addEventListener(t, fn) { (listeners[t] = listeners[t] || []).push(fn); },
        click() { (listeners.click || []).forEach((fn) => fn({ target: this })); },
        appendChild(child) { this.children.push(child); },
        setAttribute(k, v) { this.attrs[k] = v; },
        querySelector(sel) { return (this._q && this._q[sel]) || null; },
        querySelectorAll(sel) { return (this._qa && this._qa[sel]) || []; },
      };
      Object.defineProperty(el, 'innerHTML', {
        get() { return this._html || ''; },
        set(v) { this._html = v; if (v === '') this.children.length = 0; },
      });
      return el;
    }
    function makeHandEl(id, player, index) {
      const el = makeEl(id);
      el.dataset = { player: player, hand: String(index) };
      const count = makeEl(id + '-count');
      count.textContent = '1';
      const state = makeEl(id + '-state');
      state.textContent = 'ACTIVE';
      const pips = [0, 1, 2, 3, 4].map(() => makeEl(id + '-pip'));
      el._q = { '.chop-hand-count': count, '.chop-hand-state': state };
      el._qa = { '.chop-hand-fingers i': pips };
      el._count = count;
      el._state = state;
      el._pips = pips;
      return el;
    }

    const ids = ['chopPhase', 'chopTurn', 'chopPrompt', 'chopMessage', 'chopInvalid',
      'chopThinking', 'chopP1', 'chopP2', 'chopResultBanner', 'chopResultText',
      'btnChopNew', 'btnChopRestart', 'btnChopCamera', 'btnChopCamBack',
      'chopCamPanel', 'chopCamStep', 'chopHistory'];
    const byId = {};
    ids.forEach((id) => {
      const initial = (id === 'chopResultBanner' || id === 'chopCamPanel' ||
        id === 'chopInvalid' || id === 'chopThinking') ? ['hidden'] : [];
      byId[id] = makeEl(id, initial);
    });
    const hands = [
      makeHandEl('chopP1H0', 'p1', 0), makeHandEl('chopP1H1', 'p1', 1),
      makeHandEl('chopP2H0', 'p2', 0), makeHandEl('chopP2H1', 'p2', 1),
    ];
    hands.forEach((h) => { byId[h.id] = h; });

    const docListeners = {};
    const document = {
      getElementById: (id) => byId[id] || null,
      querySelectorAll: (sel) => (sel === '.chop-hand' ? hands : []),
      createElement: (tag) => makeEl(tag),
      addEventListener: (t, fn) => { (docListeners[t] = docListeners[t] || []).push(fn); },
    };

    const winListeners = {};
    const cam = {
      active: false, startCalls: [], stopCalls: 0, enabled: [],
      start(opts) { this.startCalls.push(opts); this.active = true; return Promise.resolve(); },
      stop() { this.stopCalls += 1; this.active = false; },
      setInputEnabled(v) { this.enabled.push(v); },
      isActive() { return this.active; },
    };

    // Fake timers make the AI thinking delay deterministic in tests.
    let timerSeq = 0;
    const timers = new Map();
    function fakeSetTimeout(fn, delay) {
      timerSeq += 1;
      timers.set(timerSeq, { fn, delay });
      return timerSeq;
    }
    function fakeClearTimeout(id) { timers.delete(id); }
    function pendingTimers() { return timers.size; }
    function runTimers() {
      const list = Array.from(timers.values());
      timers.clear();
      list.forEach((t) => t.fn());
    }

    const sandbox = {
      window: {
        addEventListener(t, fn) { (winListeners[t] = winListeners[t] || []).push(fn); },
        HCCamera: cam,
      },
      document,
      console,
      setTimeout: fakeSetTimeout,
      clearTimeout: fakeClearTimeout,
    };
    sandbox.window.document = document;
    vm.createContext(sandbox);
    vm.runInContext(fs.readFileSync('frontend/js/gesture-spec.js', 'utf8'), sandbox);
    vm.runInContext(fs.readFileSync('frontend/js/hand-gestures.js', 'utf8'), sandbox);
    vm.runInContext(fs.readFileSync('frontend/js/chopsticks-engine.js', 'utf8'), sandbox);
    vm.runInContext(fs.readFileSync('frontend/js/chopsticks-ai.js', 'utf8'), sandbox);
    vm.runInContext(fs.readFileSync('frontend/js/chopsticks-gesture.js', 'utf8'), sandbox);
    vm.runInContext(fs.readFileSync('frontend/js/chopsticks-app.js', 'utf8'), sandbox);

    const hand = (p, i) => byId['chop' + p.toUpperCase() + 'H' + i];
    const clickHand = (p, i) => hand(p, i).click();
    const cls = (el, c) => el.classList.contains(c);
    const activeDom = (p) => [0, 1].filter((i) => cls(hand(p, i), 'active'));
    const allPipsOn = (h) => h._pips.length === 5 && h._pips.every((p) => cls(p, 'on'));
    const EXACT = 'Invalid Hand Gesture. Please show a clear hand.';

    function playMatch(policy) {
      let guard = 0;
      while (cls(byId.chopResultBanner, 'hidden') && guard < 60) {
        guard += 1;
        const p1a = activeDom('p1');
        const p2a = activeDom('p2');
        const [a, t] = policy(p1a, p2a);
        clickHand('p1', a);
        clickHand('p2', t);
        if (cls(byId.chopResultBanner, 'hidden')) {
          if (pendingTimers() !== 1) throw new Error('expected one AI timer');
          runTimers();
        }
      }
      return guard;
    }

    (async () => {
      (docListeners['DOMContentLoaded'] || []).forEach((fn) => fn({}));
      await Promise.resolve();

      check('initial-turn', byId.chopPhase.textContent === 'YOUR TURN'
        && byId.chopTurn.textContent === 'YOUR TURN'
        && byId.chopPrompt.textContent.includes('YOUR TURN: select one of your active hands.'));
      check('initial-player-labels',
        hand('p1', 0).attrs['aria-label'].startsWith('YOU HAND 1')
        && hand('p2', 0).attrs['aria-label'].startsWith('AI HAND 1'));
      check('initial-hands', hands.every((h) => h._count.textContent === '1'
        && h._state.textContent === 'ACTIVE' && cls(h, 'active')
        && !cls(h, 'eliminated') && cls(h._pips[0], 'on')
        && !cls(h._pips[1], 'on') && !cls(h._pips[2], 'on')
        && !cls(h._pips[3], 'on') && !cls(h._pips[4], 'on')));
      check('initial-selectable', cls(hand('p1', 0), 'selectable')
        && cls(hand('p1', 1), 'selectable')
        && !cls(hand('p2', 0), 'selectable') && !cls(hand('p2', 1), 'selectable')
        && !cls(hand('p2', 0), 'targetable') && !cls(hand('p2', 1), 'targetable'));
      check('initial-controls-enabled', hands.every((h) => h.disabled === false));
      check('initial-thinking-hidden', cls(byId.chopThinking, 'hidden')
        && !cls(byId.chopP2, 'thinking'));
      check('initial-camera-off', cam.startCalls.length === 0 && !cam.active);
      check('initial-history-empty', byId.chopHistory.children.length === 1
        && byId.chopHistory.children[0].textContent === 'No moves yet.');
      check('initial-banner-hidden', cls(byId.chopResultBanner, 'hidden'));

      // AI hands cannot be selected as the human's attacker.
      clickHand('p2', 0);
      check('wrong-player-rejected',
        byId.chopMessage.textContent.includes('Select one of your own active hands first.')
        && !cls(hand('p2', 0), 'selected') && !cls(hand('p1', 0), 'selected'));

      clickHand('p1', 0);
      check('attacker-selected', cls(hand('p1', 0), 'selected')
        && !cls(hand('p1', 1), 'selected')
        && cls(hand('p2', 0), 'targetable') && cls(hand('p2', 1), 'targetable')
        && byId.chopPrompt.textContent.includes('HAND 1')
        && byId.chopPrompt.textContent.includes('active AI hand'));
      clickHand('p1', 1);
      check('own-hand-not-target',
        byId.chopMessage.textContent.includes("Now tap one of AI's active hands.")
        && cls(hand('p1', 0), 'selected') && hand('p1', 0)._count.textContent === '1');
      clickHand('p1', 0);
      check('selection-cancelled', !cls(hand('p1', 0), 'selected')
        && !cls(hand('p2', 0), 'targetable')
        && byId.chopMessage.textContent === 'Selection cleared.');

      // Human move 1: YOU HAND 1 -> AI HAND 1. AI starts thinking, not moving yet.
      clickHand('p1', 0);
      clickHand('p2', 0);
      check('human-move-applied', hand('p2', 0)._count.textContent === '2'
        && cls(hand('p2', 0)._pips[0], 'on') && cls(hand('p2', 0)._pips[1], 'on')
        && !cls(hand('p2', 0)._pips[2], 'on') && !cls(hand('p2', 0)._pips[3], 'on')
        && !cls(hand('p2', 0)._pips[4], 'on')
        && byId.chopHistory.children.length === 1
        && byId.chopHistory.children[0].textContent.startsWith('#1  YOU HAND 1')
        && byId.chopHistory.children[0].textContent.includes('1 + 1 = 2')
        && byId.chopMessage.textContent.includes('YOUR HAND 1 attacks AI HAND 1: 1 + 1 = 2.'));
      check('ai-thinking-started', byId.chopPhase.textContent === 'AI TURN'
        && byId.chopTurn.textContent === "AI'S TURN"
        && byId.chopPrompt.textContent.includes('AI is choosing its next move')
        && !cls(byId.chopThinking, 'hidden')
        && cls(byId.chopP2, 'thinking') && cls(byId.chopP2, 'active-turn')
        && hands.every((h) => h.disabled === true)
        && pendingTimers() === 1
        && byId.chopHistory.children.length === 1);
      check('ai-think-delay-short', Array.from(timers.values())[0].delay > 0
        && Array.from(timers.values())[0].delay <= 2000);

      // Human controls are blocked while the AI is thinking.
      clickHand('p1', 0);
      check('human-blocked-during-ai-thinking',
        byId.chopMessage.textContent.includes('Wait for AI')
        && !cls(hand('p1', 0), 'selected')
        && byId.chopHistory.children.length === 1);

      // Timer fires: AI moves automatically and returns control to the human.
      runTimers();
      const aiMsg = byId.chopMessage.textContent;
      check('ai-move-applied', byId.chopHistory.children.length === 2
        && byId.chopHistory.children[1].textContent.startsWith('#2  AI HAND')
        && byId.chopHistory.children[1].textContent.includes('YOU HAND')
        && byId.chopPhase.textContent === 'YOUR TURN'
        && byId.chopTurn.textContent === 'YOUR TURN'
        && byId.chopPrompt.textContent.includes('YOUR TURN')
        && cls(byId.chopThinking, 'hidden')
        && !cls(byId.chopP2, 'thinking')
        && hands.every((h) => h.disabled === false)
        && pendingTimers() === 0);
      check('ai-move-message-shows-attacker-target-counts',
        aiMsg.includes('AI HAND') && aiMsg.includes('attacks YOUR HAND')
        && aiMsg.includes('+') && aiMsg.includes('='));
      const aiAttackers = hands.filter((h) => cls(h, 'ai-attacker'));
      const aiTargets = hands.filter((h) => cls(h, 'ai-target'));
      check('ai-selection-highlight',
        aiAttackers.length === 1 && aiAttackers[0].dataset.player === 'p2'
        && aiTargets.length === 1 && aiTargets[0].dataset.player === 'p1');

      // Starting the next human selection clears the AI move highlight.
      clickHand('p1', 0);
      check('human-selection-clears-ai-highlight',
        hands.every((h) => !cls(h, 'ai-attacker') && !cls(h, 'ai-target'))
        && cls(hand('p1', 0), 'selected'));
      clickHand('p1', 0);

      // Restart resets state and wording.
      byId.btnChopRestart.click();
      check('restart-resets', hands.every((h) => h._count.textContent === '1'
        && h._state.textContent === 'ACTIVE' && !cls(h, 'eliminated'))
        && byId.chopHistory.children.length === 1
        && cls(byId.chopResultBanner, 'hidden')
        && byId.chopPhase.textContent === 'YOUR TURN'
        && byId.chopMessage.textContent === 'Game restarted. Your turn first.'
        && pendingTimers() === 0);

      // Camera mode: strict shared pipeline options, human-only gate, AI gating.
      byId.btnChopCamera.click();
      await Promise.resolve();
      check('camera-started', cam.startCalls.length === 1 && cam.active
        && !cls(byId.chopCamPanel, 'hidden') && cls(byId.btnChopCamera, 'hidden'));
      const opts = cam.startCalls[0];
      check('camera-strict-options', opts.strict === true && opts.maxHands === 2
        && typeof opts.validate === 'function' && typeof opts.onInvalid === 'function'
        && typeof opts.isAccepting === 'function' && typeof opts.sink.provide === 'function');
      const badVal = opts.validate(null, 1);
      check('camera-validator-wired', !badVal.ok && badVal.message === EXACT);
      check('camera-accepting-on-human-turn', opts.isAccepting() === true);
      check('camera-input-enabled-on-human-turn', cam.enabled[cam.enabled.length - 1] === true);

      opts.sink.provide(1);
      check('camera-selects-attacker', cls(hand('p1', 0), 'selected'));
      opts.sink.provide(1);
      check('camera-human-move-applies', hand('p2', 0)._count.textContent === '2'
        && byId.chopPhase.textContent === 'AI TURN'
        && opts.isAccepting() === false
        && cam.enabled[cam.enabled.length - 1] === false
        && pendingTimers() === 1);
      // Camera gestures are ignored while the AI thinks/plays.
      opts.sink.provide(1);
      check('camera-input-blocked-during-ai-turn',
        byId.chopHistory.children.length === 1
        && !cls(hand('p1', 0), 'selected'));

      opts.onInvalid('extra-fingers');
      check('camera-invalid-message', !cls(byId.chopInvalid, 'hidden')
        && byId.chopInvalid.textContent === EXACT);
      opts.onInvalid(null);
      check('camera-invalid-cleared', cls(byId.chopInvalid, 'hidden')
        && byId.chopInvalid.textContent === '');

      runTimers();
      check('camera-ai-move-completes-and-reopens-input',
        byId.chopHistory.children.length === 2
        && byId.chopPhase.textContent === 'YOUR TURN'
        && opts.isAccepting() === true
        && cam.enabled[cam.enabled.length - 1] === true);

      byId.btnChopCamBack.click();
      check('camera-closed', cam.stopCalls === 1 && !cam.active
        && cls(byId.chopCamPanel, 'hidden') && !cls(byId.btnChopCamera, 'hidden')
        && cls(byId.chopInvalid, 'hidden'));

      // New Game while camera open and AI thinking closes camera, cancels timer, resets.
      byId.btnChopNew.click();
      byId.btnChopCamera.click();
      await Promise.resolve();
      check('camera-reopened', cam.startCalls.length === 2 && !cls(byId.chopCamPanel, 'hidden'));
      clickHand('p1', 0);
      clickHand('p2', 0);
      check('pre-new-game-ai-thinking', pendingTimers() === 1
        && byId.chopHistory.children.length === 1);
      byId.btnChopNew.click();
      check('new-game-cancels-ai-and-closes-camera',
        cam.stopCalls === 2 && cls(byId.chopCamPanel, 'hidden')
        && !cls(byId.btnChopCamera, 'hidden') && byId.chopPhase.textContent === 'YOUR TURN'
        && pendingTimers() === 0 && byId.chopHistory.children.length === 1
        && hands.every((h) => h._count.textContent === '1'));
      runTimers();
      check('cancelled-ai-never-moves', byId.chopHistory.children.length === 1);

      // Restart while camera open also closes camera and resets.
      byId.btnChopCamera.click();
      await Promise.resolve();
      check('camera-reopened-for-restart', cam.startCalls.length === 3
        && !cls(byId.chopCamPanel, 'hidden'));
      byId.btnChopRestart.click();
      check('restart-closes-camera', cam.stopCalls === 3 && cls(byId.chopCamPanel, 'hidden')
        && !cls(byId.btnChopCamera, 'hidden')
        && byId.chopMessage.textContent === 'Game restarted. Your turn first.');

      // Leaving the page stops camera and cancels any pending AI turn.
      byId.btnChopCamera.click();
      await Promise.resolve();
      clickHand('p1', 0);
      clickHand('p2', 0);
      check('pre-pagehide-ai-pending', pendingTimers() === 1);
      (winListeners['pagehide'] || []).forEach((fn) => fn({}));
      check('pagehide-cleanup', cam.stopCalls === 4 && !cam.active
        && pendingTimers() === 0);

      // ---------- Complete matches through the real UI ----------
      byId.btnChopRestart.click();
      // Human strategy that beats this AI: first active attacker, first active target.
      const humanWinMoves = playMatch((p1a, p2a) => [p1a[0], p2a[0]]);
      const humanWinHist = Array.from(byId.chopHistory.children).map((li) => li.textContent);
      check('complete-match-human-wins', humanWinMoves >= 3
        && byId.chopResultText.textContent === 'YOU WIN!'
        && cls(byId.chopResultBanner, 'p1-win')
        && !cls(byId.chopResultBanner, 'p2-win')
        && byId.chopPhase.textContent === 'GAME OVER'
        && byId.chopTurn.textContent === 'YOU WIN'
        && byId.chopMessage.textContent.includes('You win!')
        && pendingTimers() === 0);
      check('human-win-history-alternates-and-ends-on-human',
        humanWinHist.length === humanWinMoves * 2 - 1
        && humanWinHist.every((txt, i) =>
          txt.startsWith('#' + (i + 1) + '  ' + (i % 2 === 0 ? 'YOU' : 'AI') + ' HAND'))
        && humanWinHist[humanWinHist.length - 1].includes('YOU HAND'));
      check('human-win-eliminated-both-ai-hands',
        !cls(hand('p2', 0), 'active') && !cls(hand('p2', 1), 'active')
        && cls(hand('p2', 0), 'eliminated') && cls(hand('p2', 1), 'eliminated'));
      check('eliminated-hands-show-five-pips',
        [0, 1].every((i) => allPipsOn(hand('p2', i))
          && Number(hand('p2', i)._count.textContent) >= 5));
      clickHand('p1', 0);
      check('post-win-click-rejected',
        byId.chopMessage.textContent.includes('Game over')
        && byId.chopHistory.children.length === humanWinHist.length);

      // AI-winning complete match: human uses a weak fixed policy (hand 2, target 1).
      byId.btnChopNew.click();
      const aiWinMoves = playMatch((p1a, p2a) =>
        [p1a.includes(1) ? 1 : p1a[0], p2a.includes(0) ? 0 : p2a[0]]);
      const aiWinHist = Array.from(byId.chopHistory.children).map((li) => li.textContent);
      check('complete-match-ai-wins', aiWinMoves >= 3
        && byId.chopResultText.textContent === 'AI WINS!'
        && cls(byId.chopResultBanner, 'p2-win')
        && !cls(byId.chopResultBanner, 'p1-win')
        && byId.chopPhase.textContent === 'GAME OVER'
        && byId.chopTurn.textContent === 'AI WINS'
        && byId.chopMessage.textContent.includes('AI wins!')
        && pendingTimers() === 0);
      check('ai-win-history-alternates-and-ends-on-ai',
        aiWinHist.length === aiWinMoves * 2
        && aiWinHist.every((txt, i) =>
          txt.startsWith('#' + (i + 1) + '  ' + (i % 2 === 0 ? 'YOU' : 'AI') + ' HAND'))
        && aiWinHist[aiWinHist.length - 1].includes('AI HAND'));
      check('ai-win-eliminated-both-human-hands',
        !cls(hand('p1', 0), 'active') && !cls(hand('p1', 1), 'active')
        && cls(hand('p1', 0), 'eliminated') && cls(hand('p1', 1), 'eliminated'));
      check('ai-win-eliminated-hands-show-five-pips',
        [0, 1].every((i) => allPipsOn(hand('p1', i))
          && Number(hand('p1', i)._count.textContent) >= 5));

      console.log(JSON.stringify(results));
    })().catch((e) => { console.error(e); process.exit(1); });
""")


AI_HARNESS = textwrap.dedent(r"""
    const fs = require('fs');
    const vm = require('vm');
    const sandbox = { window: {}, console };
    vm.createContext(sandbox);
    vm.runInContext(fs.readFileSync('frontend/js/chopsticks-engine.js', 'utf8'), sandbox);
    vm.runInContext(fs.readFileSync('frontend/js/chopsticks-ai.js', 'utf8'), sandbox);
    const E = sandbox.window.HCChopsticksEngine;
    const AI = sandbox.window.HCChopsticksAI;
    const results = [];
    const check = (name, cond) => results.push([name, !!cond]);

    function makeState(p1, p2, turn) {
      const hands = (list) => list.map((n) => ({ count: n || 0, active: (n || 0) > 0 }));
      return {
        turn: turn || 'p2',
        phase: 'select-attack',
        selectedAttack: null,
        winner: null,
        hands: { p1: hands(p1), p2: hands(p2) },
        history: [],
        moveNumber: 0,
      };
    }

    check('ai-identity', AI.AI_PLAYER === 'p2' && AI.HUMAN_PLAYER === 'p1'
      && AI.SEARCH_DEPTH >= 4);

    // Only acts on its own turn and only from the attack-selection phase.
    check('ai-rejects-human-turn', !AI.chooseMove(makeState([1, 1], [1, 1], 'p1')).ok
      && AI.chooseMove(makeState([1, 1], [1, 1], 'p1')).reason === 'not-ai-turn');
    const over = makeState([0, 0], [1, 1], 'p2');
    over.winner = 'p2';
    over.phase = 'over';
    check('ai-rejects-game-over', !AI.chooseMove(over).ok
      && AI.chooseMove(over).reason === 'game-over');
    const targetPhase = makeState([1, 1], [1, 1], 'p2');
    targetPhase.phase = 'select-target';
    targetPhase.selectedAttack = 0;
    check('ai-rejects-wrong-phase', !AI.chooseMove(targetPhase).ok
      && AI.chooseMove(targetPhase).reason === 'wrong-phase');

    // Takes an immediate win when one exists.
    const winState = makeState([1, 0], [4, 1], 'p2');
    const winChoice = AI.chooseMove(winState);
    check('ai-takes-immediate-win', winChoice.ok
      && winChoice.attackerHand === 0 && winChoice.targetHand === 0
      && winChoice.move.attackerPlayer === 'p2'
      && winChoice.move.targetBefore === 1 && winChoice.move.attackerCount === 4
      && winChoice.move.targetAfter === 5 && winChoice.move.eliminated === true
      && winChoice.move.winner === 'p2'
      && winChoice.state.winner === 'p2' && winChoice.state.phase === 'over'
      && winChoice.state.history.length === 1);
    check('ai-does-not-mutate-input', winState.history.length === 0
      && winState.winner === null && winState.hands.p1[0].count === 1);

    // Takes an immediate elimination even when it does not win immediately.
    const elimChoice = AI.chooseMove(makeState([1, 1], [4, 1], 'p2'));
    check('ai-takes-immediate-elimination', elimChoice.ok
      && elimChoice.attackerHand === 0 && elimChoice.move.eliminated === true
      && elimChoice.move.targetAfter === 5
      && elimChoice.state.turn === 'p1' && elimChoice.state.winner === null
      && elimChoice.state.history.length === 1);

    // Only active hands can be chosen as attacker or target.
    const onlyChoice = AI.chooseMove(makeState([0, 2], [0, 3], 'p2'));
    check('ai-uses-only-active-hands', onlyChoice.ok
      && onlyChoice.attackerHand === 1 && onlyChoice.targetHand === 1
      && onlyChoice.move.attackerCount === 3 && onlyChoice.move.targetBefore === 2
      && onlyChoice.move.targetAfter === 5 && onlyChoice.state.winner === 'p2');

    // Defensive awareness: must not leave an immediate human winning reply.
    const defenseState = makeState([1, 2], [0, 3], 'p2');
    const defenseChoice = AI.chooseMove(defenseState);
    const afterDefense = E.applyMove(defenseState, defenseChoice.attackerHand, defenseChoice.targetHand);
    let humanCanWinNow = false;
    if (afterDefense.ok && afterDefense.state.winner !== 'p2') {
      for (const a of E.activeHands(afterDefense.state, 'p1')) {
        for (const t of E.activeHands(afterDefense.state, 'p2')) {
          const r = E.applyMove(afterDefense.state, a, t);
          if (r.ok && r.state.winner === 'p1') humanCanWinNow = true;
        }
      }
    }
    check('ai-avoids-immediate-human-win', defenseChoice.ok
      && defenseChoice.attackerHand === 1 && defenseChoice.targetHand === 1
      && !humanCanWinNow);

    // Deterministic: no random choice.
    const d1 = AI.chooseMove(makeState([2, 3], [1, 4], 'p2'));
    const d2 = AI.chooseMove(makeState([2, 3], [1, 4], 'p2'));
    check('ai-deterministic', d1.ok && d2.ok
      && d1.attackerHand === d2.attackerHand && d1.targetHand === d2.targetHand);

    // Sampled states: every chosen move is legal and matches the shared engine.
    const p2Patterns = [[1, 1], [2, 1], [4, 2], [0, 3], [3, 4], [4, 4]];
    let sampled = 0;
    let allLegal = true;
    for (const a of [0, 1, 2, 3, 4]) {
      for (const b of [0, 1, 2, 3, 4]) {
        if (a === 0 && b === 0) continue;
        for (const p2 of p2Patterns) {
          const state = makeState([a, b], p2, 'p2');
          const before = JSON.stringify(state);
          const res = AI.chooseMove(state);
          sampled += 1;
          if (JSON.stringify(state) !== before) allLegal = false;
          if (!res.ok) { allLegal = false; continue; }
          if (![0, 1].includes(res.attackerHand) || ![0, 1].includes(res.targetHand)) {
            allLegal = false; continue;
          }
          if (!state.hands.p2[res.attackerHand].active || !state.hands.p1[res.targetHand].active) {
            allLegal = false; continue;
          }
          const expected = E.applyMove(state, res.attackerHand, res.targetHand);
          if (!expected.ok || JSON.stringify(expected.state) !== JSON.stringify(res.state)) {
            allLegal = false; continue;
          }
          if (res.state.history.length !== 1
            || res.state.history[0].turn !== 'p2'
            || res.state.history[0].attackerHand !== res.attackerHand
            || res.state.history[0].targetHand !== res.targetHand) {
            allLegal = false;
          }
        }
      }
    }
    check('ai-legal-moves-sampled', sampled === 24 * p2Patterns.length && allLegal);

    function simulate(humanPolicy) {
      let g = E.createGame();
      const log = [];
      let aiTurns = 0;
      while (!g.winner && g.moveNumber < 60) {
        if (g.turn === 'p1') {
          const p1a = E.activeHands(g, 'p1');
          const p2a = E.activeHands(g, 'p2');
          const [a, t] = humanPolicy(p1a, p2a, g);
          const r = E.applyMove(g, a, t);
          if (!r.ok) throw new Error('human policy made illegal move: ' + r.reason);
          g = r.state;
          log.push({ who: 'p1', outcome: r.outcome });
        } else {
          const before = g;
          const choice = AI.chooseMove(g);
          if (!choice.ok) throw new Error('AI failed: ' + choice.reason);
          if (!before.hands.p2[choice.attackerHand].active
            || !before.hands.p1[choice.targetHand].active) {
            throw new Error('AI chose inactive hand');
          }
          const expected = E.applyMove(before, choice.attackerHand, choice.targetHand);
          if (!expected.ok || JSON.stringify(expected.state) !== JSON.stringify(choice.state)) {
            throw new Error('AI state diverged from engine rules');
          }
          if (choice.state.history.length !== before.history.length + 1
            || choice.state.moveNumber !== before.moveNumber + 1) {
            throw new Error('AI made an extra or missing move');
          }
          g = choice.state;
          aiTurns += 1;
          log.push({ who: 'p2', outcome: choice.move });
        }
      }
      return { g, log, aiTurns };
    }

    function verifyAlternating(match) {
      const hist = match.g.history;
      if (hist.length !== match.log.length) return false;
      for (let i = 0; i < hist.length; i += 1) {
        const expectedTurn = i % 2 === 0 ? 'p1' : 'p2';
        if (hist[i].turn !== expectedTurn) return false;
        if (hist[i].move !== i + 1) return false;
        if (match.log[i].who !== expectedTurn) return false;
        if (match.log[i].outcome.targetAfter !== hist[i].targetAfter) return false;
        if (match.log[i].outcome.eliminated !== hist[i].eliminated) return false;
      }
      return true;
    }

    // Complete match 1: human uses the stronger first-hand/first-hand strategy;
    // the AI must lose through normal legal play.
    const humanWin = simulate((p1a, p2a) => [p1a[0], p2a[0]]);
    check('match-ai-can-lose', humanWin.g.winner === 'p1'
      && humanWin.g.phase === 'over'
      && humanWin.aiTurns >= 2
      && humanWin.g.hands.p2.every((h) => !h.active)
      && humanWin.g.hands.p1.some((h) => h.active)
      && verifyAlternating(humanWin)
      && humanWin.g.history.length === humanWin.aiTurns * 2 + 1);

    // Complete match 2: human plays a weak fixed strategy; the AI must win.
    const aiWin = simulate((p1a, p2a) =>
      [p1a.includes(1) ? 1 : p1a[0], p2a.includes(0) ? 0 : p2a[0]]);
    check('match-ai-can-win', aiWin.g.winner === 'p2'
      && aiWin.g.phase === 'over'
      && aiWin.aiTurns >= 2
      && aiWin.g.hands.p1.every((h) => !h.active)
      && aiWin.g.hands.p2.some((h) => h.active)
      && verifyAlternating(aiWin)
      && aiWin.g.history.length === aiWin.aiTurns * 2);

    // AI never acts on a human turn.
    let aiActedOnHumanTurn = false;
    let probe = E.createGame();
    for (let i = 0; i < 6 && !probe.winner; i += 1) {
      if (probe.turn === 'p1') {
        const r = AI.chooseMove(probe);
        if (r.ok) aiActedOnHumanTurn = true;
        const p1a = E.activeHands(probe, 'p1');
        const p2a = E.activeHands(probe, 'p2');
        const m = E.applyMove(probe, p1a[0], p2a[0]);
        if (!m.ok) break;
        probe = m.state;
      } else {
        const c = AI.chooseMove(probe);
        if (!c.ok) break;
        probe = c.state;
      }
    }
    check('ai-never-acts-on-human-turn', !aiActedOnHumanTurn);

    console.log(JSON.stringify(results));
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


def test_chopsticks_engine_rules_invalid_moves_win():
    _run_node(ENGINE_HARNESS)


def test_chopsticks_strict_gesture_validation_and_cheats():
    _run_node(VALIDATOR_HARNESS)


def test_chopsticks_camera_strict_mode_locks_and_releases():
    _run_node(CAMERA_HARNESS)


def test_chopsticks_ai_strategy_rules_and_complete_matches():
    _run_node(AI_HARNESS)


def test_chopsticks_landing_warning_gate():
    _run_node(LANDING_HARNESS)


def test_chopsticks_app_manual_and_camera_flow():
    _run_node(APP_HARNESS)


def test_chopsticks_page_landing_and_routes_wiring():
    frontend = REPO_ROOT / "frontend"
    landing = (frontend / "landing.html").read_text(encoding="utf-8")
    chop = (frontend / "chopsticks.html").read_text(encoding="utf-8")
    rps = (frontend / "rps.html").read_text(encoding="utf-8")
    cricket = (frontend / "index.html").read_text(encoding="utf-8")

    # Landing offers all three games; only the warning-gate script is loaded.
    assert 'href="index.html"' in landing
    assert 'href="rps.html"' in landing
    assert 'href="chopsticks.html"' in landing
    assert "HAND CRICKET" in landing and "ROCK PAPER SCISSORS" in landing
    assert "HAND CHOPSTICKS" in landing
    assert "THREE GAMES" in landing
    assert 'src="js/landing.js"' in landing
    for script in ("app.js", "game.js", "ai-engine.js", "input-provider.js",
                   "rps-engine.js", "rps-app.js", "chopsticks-engine.js",
                   "chopsticks-ai.js", "chopsticks-app.js"):
        assert f'src="js/{script}"' not in landing

    # GitHub Pages entry point: root redirects into the frontend folder and
    # .nojekyll keeps the static files untouched by Jekyll.
    root_index = (REPO_ROOT / "index.html").read_text(encoding="utf-8")
    assert "frontend/landing.html" in root_index
    assert (REPO_ROOT / ".nojekyll").exists()

    # Hand Chopsticks is behind an in-development warning gate on the landing page.
    for gate_id in ("chopWarning", "chopWarningTitle", "chopWarningDesc",
                    "chopWarningBack", "chopWarningContinue"):
        assert f'id="{gate_id}"' in landing
    assert 'class="game-card chop-card" href="chopsticks.html"' in landing
    assert 'id="chopWarningContinue" href="chopsticks.html"' in landing
    assert "WORK IN PROGRESS" in landing
    assert "STILL IN DEVELOPMENT" in landing
    assert "video/camera" in landing
    assert "GO BACK" in landing and "CONTINUE TO GAME" in landing
    assert "WIP · VS AI" in landing
    # Chopsticks page itself also carries the development notice.
    assert "chop-wip" in chop and "WORK IN PROGRESS" in chop
    assert "still in development" in chop

    # Chopsticks page reuses shared MediaPipe pipeline + independent engine/AI/app.
    for script in ("gesture-spec.js", "hand-gestures.js", "camera-input.js",
                   "chopsticks-engine.js", "chopsticks-ai.js",
                   "chopsticks-gesture.js", "chopsticks-app.js"):
        assert f'src="js/{script}"' in chop
    for script in ("app.js", "game.js", "ai-engine.js", "input-provider.js",
                   "rps-engine.js", "rps-app.js"):
        assert f'src="js/{script}"' not in chop
    assert 'class="site-back" href="landing.html"' in chop
    assert 'href="landing.html"' in chop and "RETURN TO GAME SELECTION" in chop

    # Required DOM contract for app and camera-input.
    for dom_id in ("chopPhase", "chopTurn", "chopPrompt", "chopMessage", "chopInvalid",
                   "chopThinking", "chopP1", "chopP2", "chopP1H0", "chopP1H1",
                   "chopP2H0", "chopP2H1", "chopResultBanner", "chopResultText",
                   "btnChopNew", "btnChopRestart",
                   "btnChopCamera", "btnChopCamBack", "chopCamPanel", "chopCamStep",
                   "chopHistory", "camVideo", "camOverlay", "camError", "camHandStatus",
                   "camGestureStatus", "camConfirmStatus", "camConfirmFill"):
        assert f'id="{dom_id}"' in chop
    assert chop.count('class="chop-hand"') == 4
    for player in ("p1", "p2"):
        for index in ("0", "1"):
            assert f'id="chop{player.upper()}H{index}"' in chop
            assert f'data-player="{player}" data-hand="{index}"' in chop
    assert "Invalid Hand Gesture. Please show a clear hand." in chop
    # Five pip slots per hand so an eliminated hand (count 5) shows all five.
    pip_blocks = re.findall(
        r'<span class="chop-hand-fingers" aria-hidden="true">(.*?)</span>', chop, re.S)
    assert len(pip_blocks) == 4
    assert all(block.count("<i></i>") == 5 for block in pip_blocks)
    assert "getUserMedia" not in chop
    assert "NEW GAME" in chop and "RESTART" in chop

    # Player vs AI interface: YOU vs AI, no local multiplayer wording.
    assert "<h2>YOU</h2>" in chop and "<h2>AI</h2>" in chop
    assert "YOU VS AI" in chop
    assert "PLAYER 1" not in chop and "PLAYER 2" not in chop
    assert "LOCAL 2 PLAYER" not in chop and "TWO-PLAYER" not in chop
    assert "PASS &amp; PLAY" not in landing and "PASS & PLAY" not in landing
    assert "PLAYER VS AI" in landing and "VS AI" in landing
    assert "local two-player" not in landing

    # Existing games are untouched in their script wiring.
    assert 'class="site-back" href="landing.html"' in rps
    assert 'class="site-back" href="landing.html"' in cricket
    for script in ("input-provider.js", "ai-engine.js", "game.js", "ui.js",
                   "gesture-spec.js", "hand-gestures.js", "camera-input.js", "app.js"):
        assert f'src="js/{script}"' in cricket


def test_chopsticks_flask_routes_and_vercel_rewrite():
    from backend.app import create_app

    client = create_app().test_client()
    page = client.get("/chopsticks.html")
    assert page.status_code == 200
    assert b"HAND CHOPSTICKS" in page.data
    for path in ("/js/chopsticks-engine.js", "/js/chopsticks-ai.js",
                 "/js/chopsticks-gesture.js", "/js/chopsticks-app.js",
                 "/js/landing.js", "/css/platform.css"):
        assert client.get(path).status_code == 200
    landing = client.get("/")
    assert b"chopsticks.html" in landing.data

    vercel = json.loads((REPO_ROOT / "vercel.json").read_text(encoding="utf-8"))
    rewrites = {r["source"]: r["destination"] for r in vercel["rewrites"]}
    assert rewrites["/chopsticks.html"] == "/frontend/chopsticks.html"
