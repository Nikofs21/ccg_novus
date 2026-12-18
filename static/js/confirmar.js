/* Ventana de confirmación propia (acordado 18-12-2026), en lugar del confirm() del navegador. Estilo de las ventanas de
   Hugin (.ac-overlay / .ac-sheet de main.css).

   Desde JS:   confirmar({ titulo, texto, aceptar: 'Traspasar', peligro: false }).then(function (si) { ... });
               texto: los saltos de línea se respetan; una línea en blanco separa párrafos.
   En HTML:    <button data-confirmar="¿Borrar este comentario?" data-aceptar="Borrar" data-peligro>…</button>
               (dentro de un formulario: si se confirma, se envía con ese botón).
   Esc o clic fuera = cancelar; Enter = confirmar. */
(function () {
  var capa, resolver;

  function crear() {
    capa = document.createElement('div');
    capa.className = 'ac-overlay ccg-confirmar';
    capa.innerHTML = '<div class="ac-sheet" role="alertdialog" aria-modal="true" aria-labelledby="cf-t" aria-describedby="cf-x">' +
      '<div class="ac-sheet-header"><div class="ac-sheet-title" id="cf-t"></div></div>' +
      '<div class="ac-sheet-body" id="cf-x"></div>' +
      '<div class="ac-sheet-footer"><button type="button" class="ac-sheet-cancel" data-r="0">Cancelar</button>' +
      '<button type="button" class="ac-sheet-confirm" data-r="1"></button></div></div>';
    document.body.appendChild(capa);
    capa.addEventListener('click', function (e) {
      if (e.target === capa) return cerrar(false);
      var b = e.target.closest('[data-r]'); if (b) cerrar(b.dataset.r === '1');
    });
    document.addEventListener('keydown', function (e) {
      if (!capa.classList.contains('visible')) return;
      if (e.key === 'Escape') { e.preventDefault(); cerrar(false); }
      else if (e.key === 'Enter') { e.preventDefault(); cerrar(true); }
      else if (e.key === 'Tab') {  // el foco no sale de la ventana
        var bs = capa.querySelectorAll('button'), i = Array.prototype.indexOf.call(bs, document.activeElement);
        e.preventDefault(); bs[(i + (e.shiftKey ? bs.length - 1 : 1)) % bs.length].focus();
      }
    });
  }

  function cerrar(si) {
    capa.classList.remove('visible');
    var r = resolver; resolver = null;
    if (r) r(si);
  }

  window.confirmar = function (o) {
    o = typeof o === 'string' ? { texto: o } : (o || {});
    if (!capa) crear();
    if (resolver) cerrar(false);
    capa.querySelector('#cf-t').textContent = o.titulo || 'Confirmar';
    var cuerpo = capa.querySelector('#cf-x'); cuerpo.innerHTML = '';
    String(o.texto || '').split(/\n\s*\n/).forEach(function (p) {
      var el = document.createElement('p'); el.textContent = p; cuerpo.appendChild(el);
    });
    var ok = capa.querySelector('[data-r="1"]');
    ok.textContent = o.aceptar || 'Confirmar';
    ok.classList.toggle('ac-sheet-confirm-danger', !!o.peligro);
    var previo = document.activeElement;
    capa.classList.add('visible');
    ok.focus();
    return new Promise(function (res) {
      resolver = function (si) { if (previo && previo.focus) previo.focus(); res(si); };
    });
  };

  // botones y enlaces con data-confirmar
  document.addEventListener('click', function (e) {
    var b = e.target.closest('[data-confirmar]');
    if (!b || b.dataset.confirmado) return;
    e.preventDefault(); e.stopPropagation();
    confirmar({ titulo: b.dataset.titulo, texto: b.dataset.confirmar, aceptar: b.dataset.aceptar, peligro: 'peligro' in b.dataset })
      .then(function (si) {
        if (!si) return;
        if (b.form) { b.form.requestSubmit ? b.form.requestSubmit(b) : b.form.submit(); }
        else if (b.href) { location.href = b.href; }
        else { b.dataset.confirmado = '1'; b.click(); delete b.dataset.confirmado; }
      });
  }, true);
})();
