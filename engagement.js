/* engagement.js — measures how readers move between posts (GA4).
   Events (all include post + variant):
   - module_view   : the "Keep reading" box or the end cards came into view
   - related_click : a click to another post, with module = keep_reading | cards | inline | other
   - read_depth    : how far through the article a reader got (25/50/75/100)

   variant = "single" | "three" for posts in the A/B cohort, or "none" for posts
   published after the test began. Posts with variant "none" are still fully
   tracked — they are simply excluded from the A/B comparison. Module detection
   below deliberately does NOT depend on data-variant, so untested posts still
   report keep_reading clicks and views correctly.                             */
(function () {
  'use strict';
  if (!/^\/post-/.test(location.pathname)) return;
  var post = location.pathname.replace(/\.html$/, '');
  var box = document.querySelector('.internal-links');
  var variantBox = document.querySelector('.internal-links[data-variant]');
  var variant = variantBox ? variantBox.getAttribute('data-variant') : 'none';
  function send(name, params) {
    params = params || {};
    params.post = post; params.variant = variant;
    if (window.gtag) window.gtag('event', name, params);
  }
  function moduleOf(el) {
    if (el.closest('.internal-links')) return 'keep_reading';
    if (el.closest('.related-posts')) return 'cards';
    if (el.closest('.post-body, .post-content, article')) return 'inline';
    return 'other';
  }
  document.addEventListener('click', function (e) {
    var a = e.target.closest && e.target.closest('a[href^="/post-"]');
    if (!a) return;
    send('related_click', { module: moduleOf(a), target: a.getAttribute('href') });
  });
  if ('IntersectionObserver' in window) {
    var seen = {};
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (en) {
        if (!en.isIntersecting) return;
        var m = en.target.classList.contains('related-posts') ? 'cards' : 'keep_reading';
        if (seen[m]) return; seen[m] = 1;
        send('module_view', { module: m });
        io.unobserve(en.target);
      });
    }, { threshold: 0.5 });
    if (box) io.observe(box);
    var cards = document.querySelector('.related-posts');
    if (cards) io.observe(cards);
  }
  var body = document.querySelector('.post-body, .post-content') || document.querySelector('article');
  if (body) {
    var marks = [25, 50, 75, 100], sent = {};
    var onScroll = function () {
      var r = body.getBoundingClientRect();
      var total = r.height - window.innerHeight * 0.5;
      if (total <= 0) return;
      var pct = Math.min(100, Math.max(0, (window.innerHeight * 0.5 - r.top) / total * 100));
      marks.forEach(function (m) {
        if (pct >= m && !sent[m]) { sent[m] = 1; send('read_depth', { percent: m }); }
      });
      if (sent[100]) window.removeEventListener('scroll', onScroll);
    };
    window.addEventListener('scroll', onScroll, { passive: true });
  }
})();
