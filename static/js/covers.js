/* Stable per-document cover colour.
   Hue comes from the document's primary key (golden-angle spacing), so it never
   changes when the library is searched, sorted or a document is renamed. */
(function () {
  var cards = document.querySelectorAll('[data-pk]');
  for (var i = 0; i < cards.length; i++) {
    var pk = parseInt(cards[i].getAttribute('data-pk'), 10);
    if (isNaN(pk)) continue;
    var hue = (pk * 137.508) % 360;
    cards[i].style.setProperty('--cover-h', hue.toFixed(1));
  }
})();
