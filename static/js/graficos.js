/* Tarjeta del mes en los gráficos (como el informe de obra de Hugin): al pasar el mouse (o el dedo) por un gráfico
   envuelto en .g-hover, una línea vertical sigue al punto más cercano y una tarjeta muestra sus valores.
   El servidor (web/graficos.py, con_tarjeta) deja en data-puntos: [{x: 0–1 en el ancho, titulo, filas: [[etiqueta, valor, clase]]}].
   Sirve para cualquier gráfico nuevo: basta con envolverlo con con_tarjeta. */
(function () {
  function esc(s) { return String(s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); }

  function iniciar(caja) {
    var puntos; try { puntos = JSON.parse(caja.dataset.puntos); } catch (e) { return; }
    if (!puntos || !puntos.length) return;
    var linea = document.createElement('div'); linea.className = 'g-cruz';
    var tarjeta = document.createElement('div'); tarjeta.className = 'g-tarjeta'; tarjeta.setAttribute('role', 'status');
    caja.appendChild(linea); caja.appendChild(tarjeta);
    var actual = -1;

    function mostrar(i) {
      var p = puntos[i], ancho = caja.clientWidth, x = p.x * ancho;
      if (i !== actual) {
        actual = i;
        tarjeta.innerHTML = '<div class="g-tarjeta-t">' + esc(p.titulo) + '</div>' + p.filas.map(function (f) {
          return '<div class="g-tarjeta-f"><span>' + esc(f[0]) + '</span><b class="' + esc(f[2] || '') + '">' + esc(f[1]) + '</b></div>';
        }).join('');
      }
      linea.style.left = x + 'px';
      // la tarjeta va al lado de la línea; si no cabe a la derecha, a la izquierda
      var w = tarjeta.offsetWidth, izq = x + 12;
      if (izq + w > ancho) izq = Math.max(0, x - 12 - w);
      tarjeta.style.left = izq + 'px';
      caja.classList.add('activo');
    }
    function cercano(clientX) {
      var r = caja.getBoundingClientRect(), f = (clientX - r.left) / r.width, mejor = 0;
      puntos.forEach(function (p, i) { if (Math.abs(p.x - f) < Math.abs(puntos[mejor].x - f)) mejor = i; });
      return mejor;
    }
    caja.addEventListener('pointermove', function (e) { mostrar(cercano(e.clientX)); });
    caja.addEventListener('pointerdown', function (e) { mostrar(cercano(e.clientX)); });
    caja.addEventListener('pointerleave', function (e) { if (e.pointerType === 'mouse') { caja.classList.remove('activo'); actual = -1; } });
  }

  function todos() { document.querySelectorAll('.g-hover').forEach(function (c) { if (!c.dataset.listo) { c.dataset.listo = '1'; iniciar(c); } }); }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', todos); else todos();
  document.addEventListener('htmx:afterSwap', todos);
})();
