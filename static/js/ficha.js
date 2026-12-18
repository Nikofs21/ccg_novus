/* Ficha de cuenta: hojita de proyección con totales en vivo.
   La pantalla calcula para mostrar; al guardar, el servidor vuelve a calcular cada línea y solo guarda si todo coincide
   con lo que se vio aquí. evaluar() es copia exacta de proyecciones.servicios.evaluar_formula: si se cambia una, se
   cambia la otra (los tests de servicios cubren los mismos casos). */
(function () {
  'use strict';
  var nodo = document.getElementById('datos-hojita');
  if (!nodo) return;
  var D = JSON.parse(nodo.textContent);
  var app = document.getElementById('hojita-app');
  var editable = !!D.puede_editar;

  // ---------------------------------------------------------------- números (formato chileno)
  function miles(n, dec) {
    var neg = n < 0, s = Math.abs(n).toFixed(dec), p = s.split('.');
    var ent = p[0].replace(/\B(?=(\d{3})+(?!\d))/g, '.');
    var out = ent + (p[1] ? ',' + p[1] : '');
    return (neg && /[1-9]/.test(out) ? '−' : '') + out;
  }
  function pesos(n) { return isFinite(n) ? '$' + miles(n, 0) : '—'; }
  function signo(n) { var r = Math.round(n); return r === 0 ? '0' : (r > 0 ? '+' : '') + miles(r, 0); }
  function numero(n, dec) {  // para mostrar en una celda: hasta `dec` decimales (6 por defecto), sin ceros de más.
    // Solo es cómo se ve: si la celda no se edita, se guarda el valor exacto que tenía.
    var s = miles(n, dec === undefined ? 6 : dec);
    if (s.indexOf(',') >= 0) s = s.replace(/0+$/, '').replace(/,$/, '');
    return s;
  }

  // ---------------------------------------------------------------- evaluar (igual que evaluar_formula)
  function evaluar(texto) {
    var t = String(texto == null ? '' : texto).trim().replace(/^=+/, '').replace(/ /g, '');
    if (!t) return 0;
    t = t.replace(/(\d+(?:[.,]\d+)*)%/g, '($1/100)');
    t = t.replace(/\d[\d.,]*/g, function (n) {
      if (n.indexOf(',') >= 0) n = n.replace(/\./g, '').replace(/,/g, '.');
      else if ((n.match(/\./g) || []).length > 1 || /^\d{1,3}(\.\d{3})+$/.test(n)) n = n.replace(/\./g, '');
      if (!/^\d+(\.\d+)?$/.test(n)) throw new Error('número');
      return '#' + n + '#';
    });
    // tokens: números (#…#), operadores y paréntesis
    var tok = [], i = 0;
    while (i < t.length) {
      var c = t[i];
      if (c === '#') { var j = t.indexOf('#', i + 1); tok.push(parseFloat(t.slice(i + 1, j))); i = j + 1; }
      else if ('+-*/()'.indexOf(c) >= 0) { tok.push(c); i++; }
      else throw new Error('carácter');
    }
    var k = 0;
    function expr() {
      var v = term();
      while (tok[k] === '+' || tok[k] === '-') { var op = tok[k++]; var w = term(); v = op === '+' ? v + w : v - w; }
      return v;
    }
    function term() {
      var v = factor();
      while (tok[k] === '*' || tok[k] === '/') {
        var op = tok[k++]; var w = factor();
        if (op === '/' && w === 0) throw new Error('división por cero');
        v = op === '*' ? v * w : v / w;
      }
      return v;
    }
    function factor() {
      var x = tok[k];
      if (x === '-') { k++; return -factor(); }
      if (x === '+') { k++; return +factor(); }
      if (x === '(') { k++; var v = expr(); if (tok[k++] !== ')') throw new Error('paréntesis'); return v; }
      if (typeof x === 'number') { k++; return x; }
      throw new Error('sintaxis');
    }
    var r = expr();
    if (k !== tok.length || !isFinite(r)) throw new Error('sintaxis');
    return r;
  }
  function esCalculo(texto) {
    var t = String(texto || '').trim().replace(/^=+/, '').replace(/ /g, '');
    return /[+\-*/()%]/.test(t.replace(/^[+-]+/, ''));
  }
  function formulaDe(texto) { return '=' + String(texto).trim().replace(/^=+/, ''); }

  // ---------------------------------------------------------------- estado
  var sec = 0;
  // dec: decimales que se muestran. Los pesos (precio, monto) van sin decimales; la cantidad, hasta 4. Es solo cómo se ve:
  // el valor exacto se guarda igual si la celda no se edita.
  var PESOS = 0, CANT = 4;
  function celda(valor, formula, dec) {
    return { texto: formula ? formula : numero(valor, dec), valor: valor, formula: formula || '', error: false, dec: dec };
  }
  function linea(d) {
    return { id: ++sec, seccion: d.seccion || '', descripcion: d.descripcion || '', unidad: d.unidad || '', origen: d.origen || '',
             cant: celda(d.cantidad, d.formula_cantidad, CANT), precio: celda(d.precio_unitario, d.formula_precio, PESOS) };
  }
  var S;
  function inicial() {
    return { lineas: D.lineas.map(linea), monto: celda(D.monto_directo, D.formula_monto, PESOS) };
  }
  S = inicial();
  var original = JSON.stringify(foto());
  function foto() {
    return { l: S.lineas.map(function (l) { return [l.seccion, l.descripcion, l.unidad, l.cant.valor, l.cant.formula, l.precio.valor, l.precio.formula]; }),
             m: S.lineas.length ? null : [S.monto.valor, S.monto.formula] };
  }
  function hayError() {
    if (!S.lineas.length) return S.monto.error;
    return S.lineas.some(function (l) { return l.cant.error || l.precio.error; });
  }
  function totalLinea(l) { return l.cant.valor * l.precio.valor; }
  function total() {
    if (!S.lineas.length) return S.monto.valor;
    var s = 0; S.lineas.forEach(function (l) { s += totalLinea(l); }); return s;
  }
  function cambiado() { return JSON.stringify(foto()) !== original; }

  // ---------------------------------------------------------------- pintar
  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); }
  function inp(attrs, valor, cls) {
    return '<input ' + attrs + ' class="' + (cls || '') + '" value="' + esc(valor) + '"' + (editable ? '' : ' readonly') + '>';
  }
  function celdaHtml(l, campo) {
    var c = l[campo];
    return '<td class="num' + (c.error ? ' err' : '') + '">' + inp('data-id="' + l.id + '" data-c="' + campo + '" inputmode="decimal" aria-label="' + (campo === 'cant' ? 'Cantidad' : 'Precio unitario') + '"', c.texto, 'n') +
      '<div class="res" data-res="' + l.id + '-' + campo + '">' + (c.formula && !c.error ? '= ' + numero(c.valor, c.dec) : '') + '</div></td>';
  }
  function secciones() {
    var out = [];
    S.lineas.forEach(function (l) {
      if (!out.length || out[out.length - 1].nombre !== l.seccion) out.push({ nombre: l.seccion, lineas: [] });
      out[out.length - 1].lineas.push(l);
    });
    return out;
  }
  function pintar() {
    var h = '';
    if (!S.lineas.length) {
      h += '<div class="ficha-monto"><label>Monto directo (sin hojita)</label>' +
        '<div class="num' + (S.monto.error ? ' err' : '') + '">' + inp('data-c="monto" inputmode="decimal" aria-label="Monto directo"', S.monto.texto, 'n grande') +
        '<div class="res" data-res="monto">' + (S.monto.formula && !S.monto.error ? '= ' + numero(S.monto.valor, PESOS) : '') + '</div></div>' +
        (editable ? '<button type="button" class="ficha-btn" data-act="armar">Armar hojita</button>' : '') + '</div>';
    } else {
      h += '<div class="ccg-tw"><table class="ccg-t ficha-lineas"><thead><tr><th class="l">Artículo o servicio</th><th class="l">Un</th><th>Cantidad</th><th>P. unitario</th><th>Total</th><th></th></tr></thead><tbody>';
      secciones().forEach(function (s, si) {
        var sub = 0; s.lineas.forEach(function (l) { sub += totalLinea(l); });
        h += '<tr class="sec"><td colspan="4">' + inp('data-sec="' + si + '" aria-label="Nombre de la sección" placeholder="Sección"', s.nombre, 't') +
          '</td><td class="r" data-sub="' + si + '">' + pesos(sub) + '</td><td></td></tr>';
        s.lineas.forEach(function (l) {
          h += '<tr><td>' + inp('data-id="' + l.id + '" data-c="descripcion" aria-label="Descripción" placeholder="Descripción"', l.descripcion, 't') + '</td>' +
            '<td class="un">' + inp('data-id="' + l.id + '" data-c="unidad" aria-label="Unidad"', l.unidad, 't') + '</td>' +
            celdaHtml(l, 'cant') + celdaHtml(l, 'precio') +
            '<td class="r b" data-tot="' + l.id + '">' + pesos(totalLinea(l)) + '</td>' +
            '<td>' + (editable ? '<button type="button" class="x" data-del="' + l.id + '" aria-label="Quitar línea" title="Quitar línea">✕</button>' : '') + '</td></tr>';
        });
        if (editable) h += '<tr class="add"><td colspan="6"><button type="button" class="ficha-link" data-add="' + si + '">+ Línea en ' + esc(s.nombre || 'esta sección') + '</button></td></tr>';
      });
      h += '</tbody></table></div>';
    }
    h += '<div class="ficha-total"><span>Proyección a término</span><b id="h-total">' + pesos(total()) + '</b></div>';
    if (editable) {
      h += '<div class="ficha-acciones">' + (S.lineas.length ? '<button type="button" class="ficha-btn" data-act="seccion">+ Nueva sección</button>' : '') +
        '<button type="button" class="ficha-btn" data-act="cero" id="b-cero">Dejar dinero para comprar en 0</button></div>';
    }
    app.innerHTML = h;
    numeros();
  }

  // CF y FD cambian con la proyección (FR no: gastado / ganado). Misma regla que datos.factores.
  function factores(t, err) {
    var caja = document.getElementById('factores'); if (!caja) return;
    var base = parseFloat(caja.dataset.base) || 0, fr = caja.dataset.fr === '' ? null : parseFloat(caja.dataset.fr);
    var cf = (!err && base) ? t / base : null, fd = (fr !== null && cf) ? fr / cf : null;
    var f2 = function (x) { return x === null ? '—' : miles(x, 2); };
    document.getElementById('f-cf').textContent = f2(cf);
    document.getElementById('f-fd').textContent = f2(fd);
    document.getElementById('f-fd-c').classList.toggle('neg', fd !== null && fd > 1);
    document.getElementById('f-fr-c').classList.toggle('neg', fr !== null && cf !== null && fr > cf);
  }

  // solo números (sin repintar, para no perder el foco mientras se escribe)
  function numeros() {
    var t = total(), err = hayError();
    var el = document.getElementById('h-total'); if (el) el.textContent = err ? 'revisar' : pesos(t);
    S.lineas.forEach(function (l) {
      var c = app.querySelector('[data-tot="' + l.id + '"]');
      if (c) c.textContent = (l.cant.error || l.precio.error) ? '—' : pesos(totalLinea(l));
    });
    secciones().forEach(function (s, si) {
      var c = app.querySelector('[data-sub="' + si + '"]'); if (!c) return;
      var sub = 0; s.lineas.forEach(function (l) { sub += totalLinea(l); }); c.textContent = pesos(sub);
    });
    var k = document.getElementById('k-proy'); if (k) k.textContent = err ? 'revisar' : pesos(t);
    var dpc = t - D.comprometido;
    k = document.getElementById('k-dpc');
    if (k) { k.textContent = err ? '—' : pesos(dpc); k.classList.toggle('neg', !err && Math.round(dpc) < 0); }
    k = document.getElementById('k-vs-ppto'); if (k) k.textContent = err ? '' : signo(t - D.venta) + ' vs ppto';
    k = document.getElementById('k-vs-cierre'); if (k && D.proy_cierre !== null) k.textContent = err ? '' : signo(t - D.proy_cierre);
    factores(t, err);
    var b = document.getElementById('b-cero');
    if (b) { b.disabled = err || Math.round(dpc) === 0; b.innerHTML = 'Dejar dinero para comprar en 0 <span class="ccg-muted">(' + signo(-dpc) + ')</span>'; }
    var ch = cambiado();
    var st = document.getElementById('estado');
    st.textContent = err ? 'Hay un valor que revisar' : ch ? 'Sin guardar · ' + signo(t - D.total_guardado) : 'Sin cambios';
    st.className = 'ficha-pill' + (err ? ' err' : ch ? ' pend' : '');
    var g = document.getElementById('guardar'); if (g) g.disabled = !ch || err;
    var dsc = document.getElementById('descartar'); if (dsc) dsc.disabled = !ch;
  }

  // ---------------------------------------------------------------- edición
  function buscar(id) { return S.lineas.filter(function (l) { return String(l.id) === String(id); })[0]; }
  function leerCelda(c, texto) {
    c.texto = texto;
    try {
      c.valor = evaluar(texto);
      c.formula = esCalculo(texto) ? formulaDe(texto) : '';
      c.error = false;
    } catch (e) { c.error = true; }
  }
  app.addEventListener('input', function (e) {
    var el = e.target, c = el.dataset.c;
    if (el.dataset.sec !== undefined) {
      var s = secciones()[+el.dataset.sec];
      s.lineas.forEach(function (l) { l.seccion = el.value; });
    } else if (c === 'monto') {
      leerCelda(S.monto, el.value); marcar(el, S.monto, 'monto');
    } else if (c === 'cant' || c === 'precio') {
      var l = buscar(el.dataset.id); leerCelda(l[c], el.value); marcar(el, l[c], l.id + '-' + c);
    } else if (c) {
      buscar(el.dataset.id)[c] = el.value;
    }
    numeros();
  });
  // al salir de la sección se repinta (el nombre agrupa las líneas)
  app.addEventListener('change', function (e) { if (e.target.dataset.sec !== undefined) pintar(); });
  function marcar(el, c, clave) {
    el.parentNode.classList.toggle('err', c.error);
    var r = app.querySelector('[data-res="' + clave + '"]');
    if (r) r.textContent = c.error ? 'no entiendo este valor' : (c.formula ? '= ' + numero(c.valor, c.dec) : '');
  }
  app.addEventListener('click', function (e) {
    var b = e.target.closest('button'); if (!b || !editable) return;
    if (b.dataset.del) {
      S.lineas = S.lineas.filter(function (l) { return String(l.id) !== b.dataset.del; });
      if (!S.lineas.length) S.monto = celda(0, '', PESOS);
    } else if (b.dataset.add !== undefined) {
      var s = secciones()[+b.dataset.add], ultima = s.lineas[s.lineas.length - 1];
      S.lineas.splice(S.lineas.indexOf(ultima) + 1, 0, linea({ seccion: s.nombre, cantidad: 0, precio_unitario: 0 }));
    } else if (b.dataset.act === 'seccion') {
      S.lineas.push(linea({ seccion: 'Nueva sección', cantidad: 0, precio_unitario: 0 }));
    } else if (b.dataset.act === 'armar') {
      // el monto directo pasa a ser la primera línea: la proyección no cambia
      S.lineas = [{ id: ++sec, seccion: 'Detalle', descripcion: 'Proyección anterior', unidad: 'gl', cant: celda(1, '', CANT),
                    precio: { texto: S.monto.texto, valor: S.monto.valor, formula: S.monto.formula, error: S.monto.error, dec: PESOS } }];
    } else if (b.dataset.act === 'cero') {
      dejarEnCero();
    } else return;
    pintar();
  });
  function dejarEnCero() {
    if (!S.lineas.length) { S.monto = celda(D.comprometido, '', PESOS); return; }
    S.lineas = S.lineas.filter(function (l) { return l.descripcion !== D.descripcion_ajuste; });
    var falta = D.comprometido - total();
    if (Math.abs(falta) > 0.5) {
      S.lineas.push({ id: ++sec, seccion: 'Ajuste', descripcion: D.descripcion_ajuste, unidad: 'gl', cant: celda(1, '', CANT), precio: celda(falta, '', PESOS) });
    }
  }

  // ---------------------------------------------------------------- guardar
  var enviando = false;
  function guardar() {
    if (enviando || hayError()) return;
    enviando = true;
    var errBox = document.getElementById('error'); errBox.hidden = true;
    var cuerpo = {
      version: D.version, motivo: document.getElementById('motivo').value, total: total(),
      monto: { valor: S.monto.valor, formula: S.monto.formula },
      lineas: S.lineas.map(function (l) {
        return { seccion: l.seccion, descripcion: l.descripcion, unidad: l.unidad, total: totalLinea(l), origen: l.origen || '',
                 cantidad: { valor: l.cant.valor, formula: l.cant.formula }, precio: { valor: l.precio.valor, formula: l.precio.formula } };
      })
    };
    var csrf = (document.cookie.match(/csrftoken=([^;]+)/) || [])[1] || '';
    fetch(D.url, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf }, body: JSON.stringify(cuerpo), credentials: 'same-origin' })
      .then(function (r) { return r.json().catch(function () { return { error: 'Respuesta inesperada del servidor (' + r.status + '). No se guardó nada.' }; }); })
      .then(function (r) {
        enviando = false;
        if (r.ok) { original = JSON.stringify(foto()); location.reload(); return; }
        errBox.textContent = r.error || 'No se pudo guardar.'; errBox.hidden = false;
      })
      .catch(function () { enviando = false; errBox.textContent = 'Sin conexión con el servidor: no se guardó nada.'; errBox.hidden = false; });
  }
  var g = document.getElementById('guardar'); if (g) g.addEventListener('click', guardar);
  var dsc = document.getElementById('descartar');
  if (dsc) dsc.addEventListener('click', function () {
    confirmar({ titulo: 'Descartar cambios', texto: 'Se pierden los cambios de la hojita que no se han guardado.', aceptar: 'Descartar', peligro: true })
      .then(function (si) { if (si) { S = inicial(); pintar(); } });
  });
  window.addEventListener('beforeunload', function (e) { if (cambiado() && !enviando) { e.preventDefault(); e.returnValue = ''; } });

  // ---------------------------------------------------------------- pestañas, partidas y barras
  document.querySelectorAll('.ficha-tablist [data-tab]').forEach(function (b) {
    b.addEventListener('click', function () {
      document.querySelectorAll('.ficha-tablist [data-tab]').forEach(function (x) { x.setAttribute('aria-selected', x === b); });
      document.querySelectorAll('.ficha-tab').forEach(function (p) { p.hidden = p.dataset.panel !== b.dataset.tab; });
    });
  });
  // ---------------------------------------------------------------- traspasar insumos del presupuesto (acordado 16-12-2026)
  // Agrega una sección con los insumos de las partidas (cantidad × P.U. = presupuesto). Solo cambia el borrador en pantalla.
  var SEC_PPTO = 'Presupuesto';
  var bt = document.getElementById('traspasar');
  if (bt) bt.addEventListener('click', function () {
    var ins = D.insumos || []; if (!ins.length || !editable) return;
    var suma = 0; ins.forEach(function (i) { suma += i.cantidad * i.precio_unitario; });
    var ya = S.lineas.some(function (l) { return l.seccion === SEC_PPTO; });
    var antes = total();
    confirmar({ titulo: 'Traspasar a la hojita', aceptar: 'Traspasar',
                texto: (ya ? 'La hojita ya tiene una sección "' + SEC_PPTO + '": se agregaría de nuevo.\n\n' : '') +
                       (ins.length === 1 ? 'Se agrega 1 línea' : 'Se agregan ' + ins.length + ' líneas') + ' del presupuesto por ' + pesos(suma) + '.\nLa proyección pasa de ' + pesos(antes) +
                       ' a ' + pesos(antes + suma) + '.\n\nNo se guarda nada hasta "Guardar proyección".' })
      .then(function (si) { if (si) traspasar(ins); });
  });
  function traspasar(ins) {
    if (!S.lineas.length && S.monto.valor) {  // con monto directo: el monto pasa a ser una línea, como "Armar hojita"
      S.lineas = [{ id: ++sec, seccion: 'Detalle', descripcion: 'Proyección anterior', unidad: 'gl', origen: '', cant: celda(1, '', CANT),
                    precio: { texto: S.monto.texto, valor: S.monto.valor, formula: S.monto.formula, error: S.monto.error, dec: PESOS } }];
    }
    ins.forEach(function (i) {
      S.lineas.push(linea({ seccion: SEC_PPTO, descripcion: i.descripcion, unidad: i.unidad, cantidad: i.cantidad,
                            precio_unitario: i.precio_unitario, origen: 'presupuesto' }));
    });
    pintar();
    document.getElementById('hojita').scrollIntoView({ behavior: 'smooth', block: 'start' });
  }

  var vi = document.getElementById('ver-insumos');
  if (vi) vi.addEventListener('change', function () { document.getElementById('partidas').classList.toggle('sin-insumos', !vi.checked); });
  var barras = document.querySelectorAll('.ficha-barra-h'), max = 0;
  barras.forEach(function (b) { max = Math.max(max, Math.abs(parseFloat(b.dataset.monto) || 0)); });
  barras.forEach(function (b) { b.style.width = (max ? Math.abs(parseFloat(b.dataset.monto) || 0) / max * 100 : 0) + '%'; });

  pintar();
  window.__ficha = { evaluar: evaluar, esCalculo: esCalculo };  // para pruebas desde la consola
})();
