/* Interaksi komponen gambar vektor: paralaks ilustrasi & tooltip ringan. Tanpa dependensi. */
(function () {
    'use strict';
    var kurangiGerak = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    // ---- Paralaks: lapisan hutan bergeser mengikuti kursor ----
    if (!kurangiGerak) {
        document.querySelectorAll('[data-paralaks]').forEach(function (svg) {
            var lapis = svg.querySelectorAll('.lapis');
            var wadah = svg.closest('.hero-vektor') || svg;
            wadah.addEventListener('mousemove', function (e) {
                var r = svg.getBoundingClientRect();
                var dx = (e.clientX - r.left) / r.width - 0.5, dy = (e.clientY - r.top) / r.height - 0.5;
                lapis.forEach(function (l) {
                    var k = parseFloat(l.getAttribute('data-kedalaman')) || 0;
                    l.style.transform = 'translate(' + (-dx * k).toFixed(1) + 'px,' + (-dy * k * 0.5).toFixed(1) + 'px)';
                });
            });
            wadah.addEventListener('mouseleave', function () { lapis.forEach(function (l) { l.style.transform = ''; }); });
        });
    }

    // ---- Tooltip untuk elemen SVG ber-atribut data-vektor-tip ----
    var tip = document.createElement('div');
    tip.className = 'tip-vektor';
    tip.setAttribute('role', 'tooltip');
    document.body.appendChild(tip);

    function tampil(el, x, y) {
        tip.textContent = el.getAttribute('data-vektor-tip');
        tip.classList.add('tampil');
        var w = tip.offsetWidth, h = tip.offsetHeight;
        tip.style.left = Math.min(Math.max(8, x - w / 2), window.innerWidth - w - 8) + 'px';
        tip.style.top = Math.max(8, y - h - 14) + 'px';
    }
    function sembunyi() { tip.classList.remove('tampil'); }

    document.addEventListener('mouseover', function (e) {
        var el = e.target.closest && e.target.closest('[data-vektor-tip]');
        if (el) tampil(el, e.clientX, e.clientY);
    });
    document.addEventListener('mousemove', function (e) {
        var el = e.target.closest && e.target.closest('[data-vektor-tip]');
        if (el) tampil(el, e.clientX, e.clientY); else sembunyi();
    });
    document.addEventListener('focusin', function (e) {
        var el = e.target.closest && e.target.closest('[data-vektor-tip]');
        if (!el) return;
        var r = el.getBoundingClientRect();
        tampil(el, r.left + r.width / 2, r.top);
    });
    document.addEventListener('focusout', sembunyi);
    window.addEventListener('scroll', sembunyi, { passive: true });
})();
