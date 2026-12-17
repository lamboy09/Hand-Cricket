/* Hand Chopsticks strict gesture validation.
 *
 * Reuses the shared HCSpec thresholds and HCGestures geometry helpers (the
 * same five-finger classifier Hand Cricket and RPS use) — it does not change
 * the classifier or its 0-10 gesture mapping. Chopsticks only accepts two
 * unambiguous selection gestures:
 *
 *   1 = index finger only (thumb, middle, ring, pinky folded) -> Hand 1
 *   2 = index + middle (thumb, ring, pinky folded)            -> Hand 2
 *
 * Every one of the five fingers is inspected independently. Any ambiguous
 * finger, extra extended finger, wrong finger pattern, missing landmark, or
 * more than one detected hand is rejected rather than guessed.
 */
'use strict';

(function () {
  const INVALID_MESSAGE = 'Invalid Hand Gesture. Please show a clear hand.';
  const ALLOWED = Object.freeze([1, 2]);

  function spec() {
    return (typeof window !== 'undefined' && window.HCSpec) || null;
  }
  function gestures() {
    return (typeof window !== 'undefined' && window.HCGestures) || null;
  }

  function point(landmarks, i) {
    const p = landmarks[i];
    if (!p) return null;
    const x = Array.isArray(p) ? p[0] : p.x;
    const y = Array.isArray(p) ? p[1] : p.y;
    const z = Array.isArray(p) ? (p[2] || 0) : (p.z || 0);
    if (typeof x !== 'number' || !isFinite(x) || typeof y !== 'number' || !isFinite(y) || typeof z !== 'number' || !isFinite(z)) {
      return null;
    }
    return { x: x, y: y, z: z };
  }

  function fail(reason) {
    return { ok: false, reason: reason, message: INVALID_MESSAGE };
  }

  /**
   * Validate one detected hand's landmarks.
   * @param {Array} landmarks 21 MediaPipe hand landmarks
   * @param {number} [handCount=1] number of hands MediaPipe detected in frame
   * @returns {{ok:boolean, value?:number, extended?:number, fingers?:boolean[], reason?:string, message?:string}}
   */
  function validate(landmarks, handCount) {
    if (handCount !== undefined && handCount !== null && handCount !== 1) {
      return fail(handCount > 1 ? 'multiple-hands' : 'no-hand');
    }
    if (!Array.isArray(landmarks) || landmarks.length < 21) return fail('landmarks');
    for (let i = 0; i < 21; i += 1) {
      if (!point(landmarks, i)) return fail('landmarks');
    }

    const S = spec();
    const G = gestures();
    if (!S || !G || !G._helpers || typeof G.classifyLandmarks !== 'function') {
      return fail('unavailable');
    }

    try {
      const H = G._helpers;
      const L = S.landmarks;
      const wrist = point(landmarks, L.wrist);
      const midMcp = point(landmarks, L.palmKnuckle);
      const palm = H.dist(wrist, midMcp);
      if (!isFinite(palm) || palm < 1e-6) return fail('landmarks');

      const fingers = ['index', 'middle', 'ring', 'pinky'];
      const open = {};
      for (let f = 0; f < fingers.length; f += 1) {
        const name = fingers[f];
        const J = L[name];
        const shape = H.fingerShape(landmarks, J.mcp, J.pip, J.dip, J.tip, palm);
        const st = H.fingerState(S, shape, name === 'pinky');
        // null means ambiguous / partially folded: reject, never guess.
        if (st === null) return fail('ambiguous-finger');
        open[name] = st;
      }

      const t = H.thumbState(S, H.thumbShape(landmarks, palm));
      if (t === null) return fail('ambiguous-thumb');

      // [thumb, index, middle, ring, pinky]
      const state = [t, open.index, open.middle, open.ring, open.pinky];
      const extended = state.filter(Boolean).length;

      // Exact allowed patterns. Extra extended fingers (even if the count
      // looks like a valid selection) or a different finger combination
      // are rejected.
      let expected = null;
      if (extended === 1 && !state[0] && state[1] && !state[2] && !state[3] && !state[4]) {
        expected = 1;
      } else if (extended === 2 && !state[0] && state[1] && state[2] && !state[3] && !state[4]) {
        expected = 2;
      }
      if (expected === null) {
        if (extended > 2) return fail('extra-fingers');
        return fail('wrong-pattern');
      }

      // Cross-check against the existing shared classifier output. The
      // helpers above are the classifier's own geometry, so this must agree;
      // any disagreement is treated as invalid rather than guessed.
      const classified = G.classifyLandmarks(landmarks);
      if (classified !== expected) return fail('classifier-mismatch');

      return { ok: true, value: expected, extended: extended, fingers: state };
    } catch (e) {
      return fail('landmarks');
    }
  }

  const api = { validate: validate, ALLOWED: ALLOWED, INVALID_MESSAGE: INVALID_MESSAGE };

  if (typeof window !== 'undefined') window.HCChopsticksGesture = api;
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
})();
