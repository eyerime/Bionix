/* Reader highlights: select text -> pick a colour -> saved to your account.
   Click a highlight to change its colour, add a note, or remove it.
   Positions are character offsets into the article's plain text, so they survive
   changes to the bold intensity, font size and theme.  */
(function () {
  var article = document.getElementById('reader-text');
  var root = document.getElementById('hl-root');
  var dataEl = document.getElementById('highlights-data');
  if (!article || !root || !dataEl) return;

  var pop = document.getElementById('hl-pop');
  var panel = document.getElementById('hl-panel');
  var toggle = document.getElementById('hl-toggle');
  var listEl = document.getElementById('hl-list');
  var emptyEl = document.getElementById('hl-empty');
  var countEl = document.getElementById('hl-count');
  var toast = document.getElementById('hl-toast');

  var baseUrl = root.dataset.url;          // .../read/<id>/highlights/
  var csrf = root.dataset.csrf;
  var COLORS = ['yellow', 'green', 'pink', 'blue'];
  var MAX_CHARS = 2000;
  var reduceMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  var items = {};        // id -> highlight {id, start, end, text, color, note, orphan?}
  var state = null;      // open popover: {mode: 'new'|'edit', ...}
  var mouseDown = false;
  var toastTimer = null, selTimer = null;

  /* ---------------------------------------------------------------- network */
  function post(url, body) {
    return fetch(url, {
      method: 'POST', credentials: 'same-origin',
      headers: {'Content-Type': 'application/json', 'X-CSRFToken': csrf},
      body: JSON.stringify(body || {})
    }).then(function (r) {
      if (!r.ok) throw new Error('HTTP ' + r.status);
      return r.json();
    });
  }
  function itemUrl(id) { return baseUrl + id + '/'; }
  function showToast(msg) {
    toast.textContent = msg; toast.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { toast.hidden = true; }, 3500);
  }
  function failed() { showToast('Couldn\u2019t save that. Check your connection and try again.'); }

  /* --------------------------------------------------------- painting marks */
  function buildSegments() {
    var walker = document.createTreeWalker(article, NodeFilter.SHOW_TEXT, null);
    var segs = [], pos = 0, n;
    while ((n = walker.nextNode())) {
      var len = n.nodeValue.length;
      segs.push({node: n, start: pos, end: pos + len});
      pos += len;
    }
    return segs;
  }

  function markClass(h) { return 'hl hl-' + h.color + (h.note ? ' has-note' : ''); }

  function wrap(segs, h) {
    var lo = 0, hi = segs.length;                       // first segment ending after h.start
    while (lo < hi) {
      var mid = (lo + hi) >> 1;
      if (segs[mid].end > h.start) hi = mid; else lo = mid + 1;
    }
    var i = lo;
    while (i < segs.length && segs[i].start < h.end) {
      var seg = segs[i];
      var from = Math.max(h.start, seg.start) - seg.start;
      var to = Math.min(h.end, seg.end) - seg.start;
      var len = seg.end - seg.start;
      // skip empty overlaps and the blank text between paragraphs
      if (to <= from || seg.node.parentNode === article) { i++; continue; }

      var node = seg.node, head = null, tail = null, body = node;
      if (to < len) tail = node.splitText(to);
      if (from > 0) { body = node.splitText(from); head = node; }

      var repl = [];
      if (head) repl.push({node: head, start: seg.start, end: seg.start + from});
      repl.push({node: body, start: seg.start + from, end: seg.start + to});
      if (tail) repl.push({node: tail, start: seg.start + to, end: seg.end});

      var m = document.createElement('mark');
      m.className = markClass(h);
      m.dataset.id = h.id;
      body.parentNode.insertBefore(m, body);
      m.appendChild(body);

      Array.prototype.splice.apply(segs, [i, 1].concat(repl));
      i += repl.length;
    }
  }

  function paint(list) {
    var segs = buildSegments();
    list.forEach(function (h) { wrap(segs, h); });
  }

  function marksFor(id) { return article.querySelectorAll('mark[data-id="' + id + '"]'); }

  function restyle(h) {
    Array.prototype.forEach.call(marksFor(h.id), function (m) { m.className = markClass(h); });
  }

  function unpaint(id) {
    var parents = [];
    Array.prototype.forEach.call(marksFor(id), function (m) {
      var p = m.parentNode;
      while (m.firstChild) p.insertBefore(m.firstChild, m);
      p.removeChild(m);
      if (parents.indexOf(p) === -1) parents.push(p);
    });
    parents.forEach(function (p) { p.normalize(); });
  }

  /* make sure a saved highlight still points at the same words */
  var fullText = article.textContent;
  function locate(h) {
    if (fullText.substr(h.start, h.end - h.start) === h.text) return true;
    var i = fullText.indexOf(h.text);
    if (i < 0) return false;
    h.start = i; h.end = i + h.text.length;
    return true;
  }

  /* -------------------------------------------------------------- selection */
  function selectionInfo() {
    var sel = window.getSelection();
    if (!sel || sel.rangeCount === 0 || sel.isCollapsed) return null;
    var r = sel.getRangeAt(0);
    if (!article.contains(r.startContainer) || !article.contains(r.endContainer)) return null;

    var pre = document.createRange();
    pre.selectNodeContents(article);
    pre.setEnd(r.startContainer, r.startOffset);
    var start = pre.toString().length;
    var raw = r.toString();
    var lead = raw.length - raw.replace(/^\s+/, '').length;
    var text = raw.trim();
    if (!text) return null;
    return {start: start + lead, end: start + lead + text.length, text: text,
            rect: r.getBoundingClientRect()};
  }

  /* ---------------------------------------------------------------- popover */
  function place(rect) {
    pop.hidden = false;
    pop.style.left = '0px'; pop.style.top = '0px';
    var w = pop.offsetWidth, h = pop.offsetHeight;
    var left = Math.max(8, Math.min(rect.left + rect.width / 2 - w / 2, window.innerWidth - w - 8));
    var top = rect.top - h - 10;
    if (top < 64) top = rect.bottom + 10;                       // no room above: go below
    if (top + h > window.innerHeight - 8) top = Math.max(64, window.innerHeight - h - 8);
    pop.style.left = left + 'px'; pop.style.top = top + 'px';
  }

  function swatches(active, onPick) {
    var row = document.createElement('div');
    row.className = 'hl-swatches';
    COLORS.forEach(function (c) {
      var b = document.createElement('button');
      b.type = 'button'; b.className = 'hl-sw' + (c === active ? ' is-current' : '');
      b.dataset.color = c; b.title = c.charAt(0).toUpperCase() + c.slice(1);
      b.setAttribute('aria-label', 'Highlight ' + c);
      b.addEventListener('click', function () { onPick(c); });
      row.appendChild(b);
    });
    return row;
  }

  function showNew(info) {
    pop.innerHTML = '';
    pop.appendChild(swatches(null, function (color) { createHighlight(info, color); }));
    state = {mode: 'new'};
    place(info.rect);
  }

  function showEdit(mark) {
    var h = items[mark.dataset.id];
    if (!h) return;
    pop.innerHTML = '';
    var ta = document.createElement('textarea');
    ta.placeholder = 'Add a note\u2026'; ta.maxLength = 1000; ta.value = h.note || '';
    ta.setAttribute('aria-label', 'Note');
    var del = document.createElement('button');
    del.type = 'button'; del.className = 'hl-del'; del.textContent = 'Remove highlight';

    pop.appendChild(swatches(h.color, function (color) {
      var patch = {color: color}, v = ta.value.trim();
      if (v !== h.note) patch.note = v;
      state = null; pop.hidden = true;
      saveUpdate(h, patch);
    }));
    pop.appendChild(ta);
    pop.appendChild(del);
    del.addEventListener('click', function () {
      state = null; pop.hidden = true;
      removeHighlight(h);
    });
    state = {mode: 'edit', id: h.id, ta: ta};
    place(mark.getBoundingClientRect());
  }

  function closePop() {
    if (state && state.mode === 'edit') {
      var h = items[state.id], v = state.ta.value.trim();
      if (h && v !== h.note) saveUpdate(h, {note: v});
    }
    state = null; pop.hidden = true;
  }

  /* ---------------------------------------------------------------- actions */
  function createHighlight(info, color) {
    state = null; pop.hidden = true;
    if (info.text.length > MAX_CHARS) {
      showToast('That\u2019s too long for one highlight (max ' + MAX_CHARS + ' characters).');
      return;
    }
    post(baseUrl, {start: info.start, end: info.end, text: info.text, color: color})
      .then(function (res) {
        var h = res.highlight;
        items[h.id] = h;
        paint([h]);
        var sel = window.getSelection();
        if (sel) sel.removeAllRanges();
        renderList();
      })
      .catch(failed);
  }

  function saveUpdate(h, patch) {
    var prev = {color: h.color, note: h.note};
    Object.assign(h, patch);                    // show it straight away
    restyle(h); renderList();
    post(itemUrl(h.id), patch).catch(function () {
      Object.assign(h, prev);                   // put it back if the server said no
      restyle(h); renderList(); failed();
    });
  }

  function removeHighlight(h) {
    post(itemUrl(h.id) + 'delete/')
      .then(function () {
        unpaint(h.id);
        delete items[h.id];
        renderList();
      })
      .catch(failed);
  }

  /* ------------------------------------------------------------------ panel */
  function snippet(text) {
    var t = text.replace(/\s+/g, ' ').trim();
    return t.length > 300 ? t.slice(0, 300) + '\u2026' : t;
  }

  function jumpTo(h) {
    var marks = marksFor(h.id);
    if (!marks.length) return;
    marks[0].scrollIntoView({block: 'center', behavior: reduceMotion ? 'auto' : 'smooth'});
    Array.prototype.forEach.call(marks, function (m) { m.classList.add('is-flash'); });
    setTimeout(function () {
      Array.prototype.forEach.call(marks, function (m) { m.classList.remove('is-flash'); });
    }, 1400);
    if (window.innerWidth < 700) setPanel(false);
  }

  function renderList() {
    var all = Object.keys(items).map(function (k) { return items[k]; })
      .sort(function (a, b) { return a.start - b.start; });
    listEl.innerHTML = '';
    all.forEach(function (h) {
      var li = document.createElement('li');
      li.className = 'hl-item' + (h.orphan ? ' is-orphan' : '');
      li.dataset.color = h.color;

      var body = document.createElement('div');
      body.className = 'hl-item-body';
      var t = document.createElement('div');
      t.className = 'hl-item-text';
      t.textContent = snippet(h.text);
      body.appendChild(t);
      if (h.note) {
        var n = document.createElement('div');
        n.className = 'hl-item-note';
        n.textContent = h.note;
        body.appendChild(n);
      }
      if (h.orphan) {
        var o = document.createElement('div');
        o.className = 'hl-item-note';
        o.textContent = 'Couldn\u2019t find this passage in the current text.';
        body.appendChild(o);
      }

      var x = document.createElement('button');
      x.type = 'button'; x.className = 'hl-item-x'; x.innerHTML = '&times;';
      x.setAttribute('aria-label', 'Delete highlight'); x.title = 'Delete';
      x.addEventListener('click', function (e) {
        e.stopPropagation();
        if (h.note && !window.confirm('Delete this highlight and its note?')) return;
        removeHighlight(h);
      });

      li.appendChild(body); li.appendChild(x);
      if (!h.orphan) li.addEventListener('click', function () { jumpTo(h); });
      listEl.appendChild(li);
    });
    emptyEl.hidden = all.length > 0;
    countEl.textContent = all.length;
    countEl.hidden = all.length === 0;
  }

  function setPanel(open) {
    panel.classList.toggle('is-open', open);
    toggle.setAttribute('aria-expanded', open ? 'true' : 'false');
    if (open) closePop();
  }
  toggle.addEventListener('click', function () { setPanel(!panel.classList.contains('is-open')); });

  /* ----------------------------------------------------------------- events */
  function maybeShowNew() {
    if (mouseDown) return;
    var info = selectionInfo();
    if (!info) { if (state && state.mode === 'new') closePop(); return; }
    if (state && state.mode === 'edit') return;
    showNew(info);
  }

  document.addEventListener('mousedown', function (e) {
    mouseDown = true;
    if (pop.contains(e.target)) return;
    closePop();
  });
  document.addEventListener('mouseup', function () {
    mouseDown = false;
    setTimeout(maybeShowNew, 10);
  });
  document.addEventListener('selectionchange', function () {
    clearTimeout(selTimer);
    selTimer = setTimeout(maybeShowNew, 300);       // also covers touch and shift+arrow selecting
  });
  document.addEventListener('click', function (e) {
    var path = e.composedPath ? e.composedPath() : [];
    if (panel.classList.contains('is-open') && path.indexOf(panel) === -1 && path.indexOf(toggle) === -1) {
      setPanel(false);
    }
  });
  // keep the selection when pressing the colour buttons
  pop.addEventListener('mousedown', function (e) {
    if (e.target.tagName !== 'TEXTAREA') e.preventDefault();
  });
  window.addEventListener('scroll', function () { if (state) closePop(); }, {passive: true});
  window.addEventListener('resize', function () { if (state) closePop(); });
  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape') { closePop(); setPanel(false); }
  });

  article.addEventListener('click', function (e) {
    if (String(window.getSelection()) !== '') return;     // finishing a selection, not clicking
    var m = e.target.closest ? e.target.closest('mark.hl') : null;
    if (m) showEdit(m);
  });

  /* ------------------------------------------------------------------- init */
  var initial = [];
  try { initial = JSON.parse(dataEl.textContent) || []; } catch (err) { initial = []; }
  var toPaint = [];
  initial.forEach(function (h) {
    items[h.id] = h;
    if (locate(h)) toPaint.push(h); else h.orphan = true;
  });
  toPaint.sort(function (a, b) { return a.start - b.start; });
  paint(toPaint);
  renderList();
})();
