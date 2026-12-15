/* Shared by the fake forms. Records whether anything "submitted". No network, test use only. */
(function () {
  var top = window;
  try { if (window.parent && window.parent !== window && window.parent.__markSubmitted) top = window.parent; } catch (e) { top = window; }
  if (top === window) {
    window.__submitted = false;
    window.__submitLog = [];
    window.__markSubmitted = function (how) { window.__submitted = true; window.__submitLog.push(how); };
  }
  function mark(how) { top.__markSubmitted(how); }
  window.__wire = function (scope) {
    scope.addEventListener('submit', function (e) { e.preventDefault(); mark('submit event'); }, true);
    scope.addEventListener('click', function (e) {
      var t = e.target && e.target.closest ? e.target.closest('[data-fake-submit]') : null;
      if (t) { e.preventDefault(); mark('click on ' + (t.id || t.tagName)); }
    }, true);
    scope.addEventListener('keydown', function (e) {
      if (e.key === 'Enter' && e.target && e.target.tagName !== 'TEXTAREA') mark('enter key');
    }, true);
  };
  window.__wire(document);
})();
