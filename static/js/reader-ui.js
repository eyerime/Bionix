/* Reader chrome: settings drawer, auto-hiding toolbar, "page X of Y", arrow-key page turns.
   Purely visual. Progress saving and resume live in the inline script in reader.html. */
(function () {
  var bar = document.getElementById('reader-bar');
  var panel = document.getElementById('settings-form');
  var toggle = document.getElementById('settings-toggle');
  var indicator = document.getElementById('page-indicator');
  var page = document.querySelector('.book-page');
  if (!bar || !panel || !toggle) return;

  var reduceMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  /* settings drawer */
  function setOpen(open) {
    panel.classList.toggle('is-open', open);
    toggle.setAttribute('aria-expanded', open ? 'true' : 'false');
    if (open) bar.classList.remove('is-hidden');
  }
  toggle.addEventListener('click', function () { setOpen(!panel.classList.contains('is-open')); });
  document.addEventListener('click', function (e) {
    if (panel.classList.contains('is-open') && !panel.contains(e.target) && !toggle.contains(e.target)) {
      setOpen(false);
    }
  });

  /* "page X of Y" = screens of text, like flipping through a book */
  function updatePages() {
    if (!indicator) return;
    var vh = window.innerHeight;
    var total = Math.max(1, Math.ceil(document.documentElement.scrollHeight / vh));
    var atEnd = window.scrollY + vh >= document.documentElement.scrollHeight - 2;
    var current = atEnd ? total : Math.min(total, Math.floor(window.scrollY / vh) + 1);
    indicator.textContent = 'Page ' + current + ' of ' + total;
  }

  /* toolbar hides while reading down, returns when scrolling up */
  var lastY = window.scrollY;
  function onScroll() {
    var y = window.scrollY;
    updatePages();
    if (panel.classList.contains('is-open')) { lastY = y; return; }
    if (y < 80 || y < lastY - 4) bar.classList.remove('is-hidden');
    else if (y > lastY + 4) bar.classList.add('is-hidden');
    lastY = y;
  }
  window.addEventListener('scroll', onScroll, { passive: true });
  window.addEventListener('resize', updatePages);
  window.addEventListener('load', updatePages);
  updatePages();

  /* tap / click the page to bring the toolbar back (ignored while selecting text) */
  if (page) {
    page.addEventListener('click', function () {
      if (String(window.getSelection()) !== '') return;
      bar.classList.toggle('is-hidden');
    });
  }

  /* keyboard: left/right arrows turn a page, Esc closes settings */
  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape') { setOpen(false); return; }
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    if (/^(INPUT|SELECT|TEXTAREA)$/.test(e.target.tagName)) return;
    var step = window.innerHeight * 0.88;
    if (e.key === 'ArrowRight') {
      e.preventDefault();
      window.scrollBy({ top: step, behavior: reduceMotion ? 'auto' : 'smooth' });
    } else if (e.key === 'ArrowLeft') {
      e.preventDefault();
      window.scrollBy({ top: -step, behavior: reduceMotion ? 'auto' : 'smooth' });
    }
  });
})();
