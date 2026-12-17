/* Landing page game gate.
 *
 * Hand Chopsticks is playable but still in development (camera/video
 * gesture tracking isn't perfect yet), so show a warning dialog before
 * entering it. The other games are not affected.
 */
'use strict';

(function () {
  const card = document.querySelector('.chop-card');
  const gate = document.getElementById('chopWarning');
  if (!card || !gate) return;

  const backBtn = document.getElementById('chopWarningBack');
  const continueBtn = document.getElementById('chopWarningContinue');
  let lastFocus = null;

  function isOpen() {
    return !gate.classList.contains('hidden');
  }

  function open(ev) {
    if (ev) ev.preventDefault();
    lastFocus = document.activeElement;
    gate.classList.remove('hidden');
    if (continueBtn && typeof continueBtn.focus === 'function') continueBtn.focus();
  }

  function close() {
    gate.classList.add('hidden');
    if (lastFocus && typeof lastFocus.focus === 'function') lastFocus.focus();
  }

  card.addEventListener('click', open);
  if (backBtn) backBtn.addEventListener('click', close);
  gate.addEventListener('click', function (ev) {
    if (ev.target === gate) close();
  });
  document.addEventListener('keydown', function (ev) {
    if (!isOpen()) return;
    if (ev.key === 'Escape' || ev.key === 'Esc') {
      ev.preventDefault();
      close();
      return;
    }
    if (ev.key === 'Tab' && backBtn && continueBtn) {
      // Keep keyboard focus inside the warning dialog.
      const first = backBtn;
      const last = continueBtn;
      if (ev.shiftKey && document.activeElement === first) {
        ev.preventDefault();
        last.focus();
      } else if (!ev.shiftKey && document.activeElement === last) {
        ev.preventDefault();
        first.focus();
      }
    }
  });
})();
