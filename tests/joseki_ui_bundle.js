    // ══ J3: JOSEKIS — pestaña y modo aprender (REQUISITOS_JOSEKI.md J-30..J-43) ══
    // El contenido llega compilado por import_joseki.py (joseki/<fichero>.json +
    // manifest.json). Bloque 1: funciones PURAS (sin DOM ni estado global),
    // extraídas y probadas en Node por extract_joseki.py + test_joseki.js.
    // Bloque 2: UI al estilo del visor de partidas (gm*).

    // J3: simetrías del tablero 19x19 (J-40). t en 0..7: bit 4 = transponer,
    // bit 1 = espejo horizontal, bit 2 = espejo vertical. Los pases no cambian.
    function jsXform(m, t) {
      if (m === 'pass') return m;
      let x = m.charCodeAt(0) - 97, y = m.charCodeAt(1) - 97;
      if (t & 4) { const s = x; x = y; y = s; }
      if (t & 1) x = 18 - x;
      if (t & 2) y = 18 - y;
      return String.fromCharCode(97 + x) + String.fromCharCode(97 + y);
    }
    function jsXformInv(m, t) {
      if (m === 'pass') return m;
      let x = m.charCodeAt(0) - 97, y = m.charCodeAt(1) - 97;
      if (t & 2) y = 18 - y;
      if (t & 1) x = 18 - x;
      if (t & 4) { const s = x; x = y; y = s; }
      return String.fromCharCode(97 + x) + String.fromCharCode(97 + y);
    }
    // J3: símbolo + color de un fantasma (J-31: color Y forma, no solo tono).
    function jsMarkInfo(n) {
      if (n.ctx) return { sym: '◆', color: '#a07cd8', kind: 'context' };   // J3.2: nodo de contexto (piedras añadidas)
      if (n.it && !n.implicit) return { sym: '?', color: '#4a8fe7', kind: 'whatif' };
      if (n.q === 'bad') return { sym: '✕', color: '#d45030', kind: 'bad' };
      if (n.q === 'doubtful') return { sym: '▲', color: '#e0a030', kind: 'doubtful' };
      if (n.te) return { sym: '★', color: '#5cb868', kind: 'tesuji' };
      return { sym: '●', color: '#5cb868', kind: 'good' };
    }
    // J3: opciones visibles en un nodo. El pase implícito (rama ¿y si? del mismo
    // color, J-75) no se muestra como opción: se aplanan sus hijos IT y se
    // recuerda en "via" para que el sistema lo juegue antes de la piedra.
    // J3.2: un nodo de contexto es una opción con ctx=true (chip, nunca fantasma).
    function jsOptions(node, showWhatif) {
      const out = [];
      for (const k of (node.ch || [])) {
        if (k.it && !showWhatif) continue;
        if (k.implicit) {
          for (const g of (k.ch || [])) out.push(Object.assign({ m: g.m, c: g.c, pass: g.m === 'pass', node: g, via: k }, jsMarkInfo(g)));
        } else {
          out.push(Object.assign({ m: k.m, c: k.c, pass: k.m === 'pass', ctx: !!k.ctx, node: k, via: null }, jsMarkInfo(k)));
        }
      }
      return out;
    }
    // J3: final de línea = sin hijos que no sean ramas ¿y si? (J-71). Mismo
    // criterio que is_endpoint() de joseki_lib.py; un pase implícito nunca lo es.
    function jsIsEndpoint(node) {
      if (node.implicit) return false;
      return !(node.ch || []).some(k => !k.it);
    }
    // J3: señal tras jugar un nodo (J-34): mala -> rojo; final de línea -> verde.
    function jsSignal(node) {
      return { bad: node.q === 'bad', end: jsIsEndpoint(node) };
    }
    // J3: nombres de variante de la rama recorrida (para #board-hint; JA: lista).
    function jsNamePath(stack) {
      return stack.filter(n => n.name).map(n => n.name);
    }
    // J3.1: ¿se dibujan los fantasmas? Siempre con "all ghosts"; si no, solo
    // cuando hay 2+ opciones visibles (pases incluidos, what-if ya filtrado).
    // J3.2: los contextos no cuentan: son escenarios, no alternativas que adivinar.
    function jsGhostsVisible(opts, showAll) {
      return !!showAll || opts.filter(o => !o.ctx).length >= 2;
    }
    // JN: números de jugada de una rama (nodos desde la raíz). Cuentan las
    // jugadas y los pases (también el implícito); los contextos no. Por punto
    // vale la última jugada, y solo si su piedra sigue en el tablero:
    // onBoard(m, c) dice si en m (coordenadas del fichero) hay piedra de color c.
    function jsNumbers(stack, onBoard) {
      const last = new Map();
      let n = 0;
      for (const node of stack) {
        if (node.ctx) continue;
        n++;
        if (node.m === 'pass') continue;
        last.set(node.m, { m: node.m, c: node.c, n });
      }
      return [...last.values()].filter(o => onBoard(o.m, o.c));
    }
    // JP: práctica de una rama en la esquina opuesta (puras). Limpia = ninguna
    // jugada ¿y si? (IT, también el pase implícito), mala (BM) ni dudosa; los
    // contextos y los tenukis buenos (pase sin marca) sí cuentan como limpios.
    function jsIsCleanNode(n) { return !n.it && n.q !== 'bad' && n.q !== 'doubtful'; }
    function jsIsCleanLeaf(stack) {
      if (!stack.length) return false;
      const last = stack[stack.length - 1];
      return !last.ctx && jsIsEndpoint(last) && stack.every(jsIsCleanNode) && jsTenukis(stack).length <= 1;   // JA: con 2+ tenukis no es realista
    }
    // 180° respecto a lo que se ve: los espejos de t se aplican tras transponer,
    // así que basta con invertir los dos bits de espejo.
    function jsOppSym(t) { return t ^ 3; }
    // Puntos con piedra de una rama (jugadas y piedras de contexto), en el fichero.
    function jsBranchPoints(stack) {
      const out = [];
      for (const n of stack) {
        if (n.ctx) { for (const c of ['B', 'W']) for (const m of (n.ctx[c] || [])) out.push(m); }
        else if (n.m !== 'pass') out.push(n.m);
      }
      return out;
    }
    // ¿Chocaría la práctica (t^3) con la referencia (t)? Mismo punto o vecino,
    // también en diagonal: las dos zonas nunca se tocan.
    function jsOverlaps(stack, t, tp = jsOppSym(t)) {
      const pts = jsBranchPoints(stack);
      const a = pts.map(m => jsXy(jsXform(m, t))), b = pts.map(m => jsXy(jsXform(m, tp)));
      return a.some(p => b.some(q => Math.abs(p.x - q.x) <= 1 && Math.abs(p.y - q.y) <= 1));
    }
    // JD1: la orientación t reflejada en la diagonal de la esquina de la rama (el joseki por el otro lado).
    function jsMirrorSym(t, stack) {
      const p = jsXy(jsBranchPoints(stack)[0]);
      return t ^ ((p.x > 9) === (p.y > 9) ? 4 : 7);
    }
    // JD1: ¿sigue siendo simétrica la rama antes de la jugada idx? Entonces vale por los dos lados.
    function jsSymmetricUntil(stack, idx) {
      const t = jsMirrorSym(0, stack), same = m => jsXform(m, t) === m;
      return stack.slice(0, idx).every(n => n.ctx ? ['B', 'W'].every(c => (n.ctx[c] || []).every(m => n.ctx[c].includes(jsXform(m, t)))) : n.m === 'pass' || same(n.m));
    }
    // Una jugada (o 'pass') en el turno idx: 'ok' si es la que toca; 'later' si
    // esa piedra está en la rama pero más adelante; 'wrong' si no está.
    function jsPrCheck(stack, idx, m) {
      const cur = stack[idx];
      if (cur && !cur.ctx && cur.m === m) return 'ok';
      if (m === 'pass') return 'wrong';
      for (let j = idx + 1; j < stack.length; j++) if (!stack[j].ctx && stack[j].m === m) return 'later';
      return 'wrong';
    }
    // Número de jugada de cada nodo de la rama (como jsNumbers; los contextos, 0).
    function jsMoveNumberAt(stack, i) {
      if (stack[i].ctx) return 0;
      let n = 0;
      for (let j = 0; j <= i; j++) if (!stack[j].ctx) n++;
      return n;
    }
    function jsPrNextMode(mode) { return mode === 'B' ? 'W' : mode === 'W' ? 'BW' : 'B'; }
    // JF: ramas limpias completas que salen de la rama prefix (nodo node), en el
    // orden del árbol. Si prefix ya pasa por algo no limpio, ninguna (lo comprueba
    // jsIsCleanLeaf; solo se baja por hijos limpios para no recorrer de más).
    function jsCleanLeaves(node, prefix) {
      const out = [];
      (function walk(n, st) {
        if (st.length && jsIsCleanLeaf(st)) out.push(st);
        for (const k of (n.ch || [])) if (jsIsCleanNode(k)) walk(k, st.concat([k]));
      })(node, prefix.slice());
      return out;
    }
    // JF: quién juega a continuación (sente) al acabar la rama: el color contrario
    // al de la última jugada (los pases cuentan, los contextos no).
    function jsSente(stack) {
      for (let i = stack.length - 1; i >= 0; i--) if (!stack[i].ctx) return stack[i].c === 'B' ? 'W' : 'B';
      return 'B';
    }
    // JF: colores que hacen tenuki (pase sin marca) en la rama, en orden.
    function jsTenukis(stack) { return stack.filter(n => !n.ctx && n.m === 'pass').map(n => n.c); }
    // JA: texto de la franja de estado. names = nombres de variante de la rama,
    // tail = estado y avisos (siempre visibles). Si los nombres pasan de budget
    // caracteres se quitan por el principio y se pone «…»; full = todo, para el
    // tooltip. Sin nombres ni estado, el nombre del fichero.
    function jsHintText(file, names, tail, budget) {
      const full = names.concat(tail).join(' · ') || file;
      let kept = names.slice();
      while (kept.length > 1 && kept.join(' · ').length > budget) kept.shift();
      const head = kept.length < names.length ? ['…'].concat(kept) : kept;
      return { text: head.concat(tail).join(' · ') || file, full };
    }
    // JF: piedras capturadas al acabar la rama: la última jugada de cada punto
    // cuya piedra ya no está (onBoard como en jsNumbers).
    function jsCaptured(stack, onBoard) { return jsNumbers(stack, (m, c) => !onBoard(m, c)); }

    // ── J3: UI ──
    let jsActive = false;       // true con la pestaña Josekis activa (análogo a gmActive)
    let jsManifest = null;      // { format, files: [{ file, json, hash, lines }] }
    let jsEntry = null;         // entrada del manifiesto abierta
    let jsData = null;          // JSON compilado del fichero abierto
    let jsStack = [];           // nodos recorridos desde la raíz (la raíz no entra)
    let jsSym = 0;              // orientación actual (0 = la del fichero)
    let jsShowWhatif = true;    // mostrar ramas ¿y si?
    let jsShowAll = true;       // J3.1: fantasmas también con una sola continuación
    let jsNotice = '';          // aviso de un solo render (p. ej. tenuki implícito)
    let jsShowNums = false;     // JN: números de jugada en la rama desplegada
    let jsMode = 'view';        // JP: 'view' (visor) | 'practice'
    let jsPr = null;            // JP: práctica en curso
    let jsPrTimer = null;       // JP: respuesta pendiente de la app
    let jsPrMode = 'BW';        // JP: color que juega Victor ('B' | 'W' | 'BW')
    let jsPh = null;            // JF: foto final { list: [ramas], i }
    let jsShowCaps = false;     // JF: capturadas como fantasmas en la foto

    function jsNode() { return jsStack.length ? jsStack[jsStack.length - 1] : jsData.root; }
    // JN: componente único de números (visor y pista de la práctica): list = [{m, n}]
    // en coordenadas del fichero, t = orientación; stoneAt(x, y) en coordenadas de
    // pantalla (1 negra, -1 blanca, 0 vacío) para elegir el color del texto.
    function jsDrawNumbers(list, t, stoneAt) {
      for (const o of list) {
        const p = jsXy(jsXform(o.m, t)), sc = stoneAt(p.x, p.y);
        wgoBoard.addObject({ x: p.x, y: p.y, type: WGo.Board.drawHandlers['LB'], text: String(o.n), c: sc === 1 ? 'white' : sc === -1 ? 'black' : '#333', _num: true });
      }
    }
    // J3.1: preferencias de los checks, por navegador (localStorage protegido)
    function jsPrefGet(k, d) { try { const v = localStorage.getItem(k); return v === null ? d : v === '1'; } catch (e) { return d; } }
    function jsPrefSet(k, v) { try { localStorage.setItem(k, v ? '1' : '0'); } catch (e) { } }
    function jsXy(m) { return { x: m.charCodeAt(0) - 97, y: m.charCodeAt(1) - 97 }; }

    async function jsLoadManifest() {
      const list = document.getElementById('js-list');
      const msg = t => { list.innerHTML = ''; const d = document.createElement('div'); d.style.cssText = 'padding:24px 14px;font-family:var(--mono);font-size:9px;color:var(--dim2);text-align:center'; d.textContent = t; list.appendChild(d); };
      try {
        const r = await fetch(SGF_BASE + 'joseki/manifest.json', { cache: 'no-store' });
        if (!r.ok) throw new Error('HTTP ' + r.status);
        const man = await r.json();
        if (!man || man.format !== 1 || !Array.isArray(man.files)) throw new Error('manifest format');
        jsManifest = man;
      } catch (e) {
        console.warn('jsLoadManifest', e);
        if (!jsManifest) { msg('No joseki files available (offline or not published yet)'); return; }
      }
      if (!jsManifest.files.length) { msg('No joseki files'); return; }
      list.innerHTML = '';
      for (const f of jsManifest.files) {
        const div = document.createElement('div');
        div.style.cssText = 'padding:7px 14px;font-family:var(--mono);font-size:9px;color:var(--text);cursor:pointer;border-bottom:1px solid var(--border);transition:background .1s;';
        div.textContent = f.file;
        const sub = document.createElement('div');
        sub.style.cssText = 'font-size:8px;color:var(--dim2);margin-top:2px;';
        sub.textContent = f.lines != null ? f.lines + ' lines' : '';   // manifiesto anterior (sin lines): nada
        div.appendChild(sub);
        div.addEventListener('mouseenter', () => div.style.background = 'var(--hover)');
        div.addEventListener('mouseleave', () => div.style.background = '');
        div.addEventListener('click', () => jsOpenFile(f));
        list.appendChild(div);
      }
    }

    async function jsFetchFile(entry) {
      const r = await fetch(SGF_BASE + 'joseki/' + encodeURIComponent(entry.json) + '?h=' + encodeURIComponent(entry.hash));
      if (!r.ok) throw new Error('HTTP ' + r.status);
      const data = await r.json();
      if (!data || data.format !== 1 || !data.root) throw new Error('joseki format');
      return data;
    }
    async function jsOpenFile(entry) {
      try {
        const data = await jsFetchFile(entry);
        jsEntry = entry; jsData = data; jsStack = []; jsSym = 0; jsNotice = '';
        jsLeaveModes();   // JP: abrir un fichero vuelve al visor
        if (!wgoBoard || boardSize !== 19) initBoard(19);
        jsRender(null);
        switchToBoard();
      } catch (e) { console.warn('jsOpenFile', e); alert('Error loading joseki file: ' + e.message); }
    }

    function jsRender(signal) {
      if (!jsData || !wgoBoard) return;
      const node = jsNode();
      clearBoard();
      // Posición: WGo.Game aplica capturas; la legalidad ya la validó el importador.
      const game = new WGo.Game(19, 'NONE', true, false);
      const ctxPts = [];   // J3.2: piedras de contexto de la pila (para el cuadrado)
      let lastCaptured = false;   // la última entrada de la pila capturó (sonido de captura)
      for (const n of jsStack) {
        lastCaptured = false;
        if (n.ctx) {         // J3.2: el contexto añade piedras, sin capturas ni cambio de turno
          for (const c of ['B', 'W']) for (const m of (n.ctx[c] || [])) {
            const p = jsXy(jsXform(m, jsSym));
            game.setStone(p.x, p.y, c === 'B' ? WGo.B : WGo.W);
            ctxPts.push(p);
          }
          continue;
        }
        if (n.m === 'pass') continue;
        const p = jsXy(jsXform(n.m, jsSym));
        lastCaptured = capturedAny(game.play(p.x, p.y, n.c === 'B' ? WGo.B : WGo.W));
      }
      const pos = game.getPosition();
      for (let x = 0; x < 19; x++) for (let y = 0; y < 19; y++) {
        const v = pos.get(x, y);
        if (v === WGo.B) wgoBoard.addObject({ x, y, c: 1 });
        else if (v === WGo.W) wgoBoard.addObject({ x, y, c: -1 });
      }
      const stoneAt = (x, y) => { const v = pos.get(x, y); return v === WGo.B ? 1 : v === WGo.W ? -1 : 0; };
      // Último movimiento (como en Games); con los números activos, el número ya lo dice
      if (jsShowNums) jsDrawNumbers(jsNumbers(jsStack, (m, c) => { const p = jsXy(jsXform(m, jsSym)); return stoneAt(p.x, p.y) === (c === 'B' ? 1 : -1); }), jsSym, stoneAt);
      else if (jsStack.length && node.m !== 'pass' && !node.ctx) { const p = jsXy(jsXform(node.m, jsSym)); wgoBoard.addObject({ x: p.x, y: p.y, type: 'CR' }); }
      // Marcas del nodo (J-76), rotadas con el tablero. J3.2: LB = [[coord, texto], ...]
      const labelled = new Set();
      for (const [t, list] of Object.entries(node.marks || {})) {
        const h = WGo.Board.drawHandlers[t];
        if (!h) continue;
        for (const m of list) {
          const isLb = t === 'LB';
          const p = jsXy(jsXform(isLb ? m[0] : m, jsSym)), sc = stoneAt(p.x, p.y);
          const obj = { x: p.x, y: p.y, type: h, c: sc === 1 ? 'white' : sc === -1 ? 'black' : '#333' };
          if (isLb) { obj.text = m[1]; labelled.add(p.x + ',' + p.y); }
          wgoBoard.addObject(obj);
        }
      }
      // J3.2: cuadrado en las piedras de contexto que siguen en el tablero, salvo si llevan letra
      for (const p of ctxPts) {
        const sc = stoneAt(p.x, p.y);
        if (!sc || labelled.has(p.x + ',' + p.y)) continue;
        wgoBoard.addObject({ x: p.x, y: p.y, type: WGo.Board.drawHandlers['SQ'], c: sc === 1 ? 'white' : 'black' });
      }
      // Opciones: fantasmas en el tablero; pases como chips (J-31, J-74)
      const opts = jsOptions(node, jsShowWhatif);
      const drawGhosts = jsGhostsVisible(opts, jsShowAll);   // J3.1
      jsClosePop();
      const seen = new Set();
      for (const o of opts) {
        if (o.pass || o.ctx || !drawGhosts) continue;
        const p = jsXy(jsXform(o.m, jsSym)), key = p.x + ',' + p.y;
        if (seen.has(key)) continue;   // varias opciones en el mismo punto: se elige al pulsar
        seen.add(key);
        wgoBoard.addObject({ x: p.x, y: p.y, c: o.c === 'B' ? 1 : -1, type: 'outline' });
        wgoBoard.addObject({ x: p.x, y: p.y, type: WGo.Board.drawHandlers['LB'], text: o.sym, c: o.color });
      }
      const ctxOpts = opts.filter(o => o.ctx);   // J3.2: los contextos, siempre visibles
      if (drawGhosts) jsRenderChoices(opts.filter(o => o.pass).concat(ctxOpts));
      else jsRenderNeutralPass(opts.filter(o => o.pass), ctxOpts);   // J3.1: sin pistas, pero se puede pasar
      // Comentario (J-35: siempre visible en modo aprender)
      const cb = document.getElementById('comment-box');
      cb.textContent = jsStack.length ? (node.comment || '') : (jsData.description || '');
      // Señal (J-34)
      const bw = document.getElementById('board-wrap');
      bw.classList.remove('board-ok', 'board-bad', 'board-choice');
      // Igual que en problemas: toda piedra jugada suena a piedra/captura y, si
      // cierra la línea o es mala, suena además right/wrong encima.
      if (signal && signal.tenuki) playSound(tenukiSfx(signal.tenuki));
      if (signal && signal.moved) playStoneSound(lastCaptured);
      if (signal && signal.bad) { bw.classList.add('board-bad'); playSound('wrong'); }
      else if (signal && signal.end) { bw.classList.add('board-ok'); playSound('right'); }
      // Cabecera: ruta de nombres + estado (JA: recortada; completa en el tooltip)
      jsSetHint(jsStack, [jsStack.length && jsIsEndpoint(node) ? 'End of line' : '', jsNotice]);
      jsNotice = '';
      jsSetupBoardClick();
      jsUpdateControls();
    }

    // J3: chips bajo el tablero (pases, o la elección cuando varias opciones
    // comparten punto). Cada chip lleva el mismo símbolo/color que los fantasmas.
    function jsChoiceButton(o) {
      const b = document.createElement('button');
      b.className = 'ctrl-btn';
      const s = document.createElement('span');
      s.style.color = o.color; s.textContent = o.sym + ' ';
      b.appendChild(s);
      b.appendChild(document.createTextNode(o.ctx ? 'Context · ' + (o.node.name || '?')   // J3.2
        : (o.pass ? 'Pass' : o.m.toUpperCase()) + ' (' + o.c + ')' + (o.node.name ? ' · ' + o.node.name : '')));
      b.addEventListener('click', () => jsPlay(o));
      return b;
    }
    function jsRenderChoices(opts) {
      const zone = document.getElementById('js-choices');
      zone.innerHTML = '';
      for (const o of opts) zone.appendChild(jsChoiceButton(o));
    }
    // J3.1: con los fantasmas ocultos, un botón Pass sin símbolo (no desvela si
    // pasar es una opción); si el nodo no tiene pase, no hace nada.
    // J3.2: los chips de contexto se añaden detrás (siempre visibles).
    function jsRenderNeutralPass(passOpts, ctxOpts) {
      const zone = document.getElementById('js-choices');
      zone.innerHTML = '';
      const b = document.createElement('button');
      b.className = 'ctrl-btn';
      b.textContent = 'Pass';
      b.addEventListener('click', () => { if (passOpts.length === 1) jsPlay(passOpts[0]); });
      zone.appendChild(b);
      for (const o of (ctxOpts || [])) zone.appendChild(jsChoiceButton(o));
    }
    // J3.1: menú flotante anclado a la intersección (varias opciones en el
    // mismo punto). Se cierra al elegir, al pulsar fuera, con Escape o al repintar.
    function jsShowPop(hits, x, y) {
      let pop = document.getElementById('js-pop');
      if (!pop) {
        pop = document.createElement('div');
        pop.id = 'js-pop';
        pop.style.cssText = 'position:fixed;z-index:1200;display:none;flex-direction:column;gap:4px;padding:6px;background:var(--panel);border:1px solid var(--border2);border-radius:3px;box-shadow:0 8px 24px rgba(0,0,0,.6);';
        document.body.appendChild(pop);
      }
      pop.innerHTML = '';
      for (const o of hits) pop.appendChild(jsChoiceButton(o));
      const rect = wgoBoard.element.getBoundingClientRect();
      const px = rect.left + (wgoBoard.left + x * wgoBoard.fieldWidth) / wgoBoard.pixelRatio;
      const py = rect.top + (wgoBoard.top + y * wgoBoard.fieldHeight) / wgoBoard.pixelRatio;
      pop.style.display = 'flex';
      const w = pop.offsetWidth || 160, h = pop.offsetHeight || 60;
      const vw = window.innerWidth || 1024, vh = window.innerHeight || 768;
      let left = px + 10, top = py + 10;
      if (left + w > vw - 4) left = Math.max(4, px - w - 10);
      if (top + h > vh - 4) top = Math.max(4, py - h - 10);
      pop.style.left = left + 'px'; pop.style.top = top + 'px';
    }
    function jsClosePop() {
      const pop = document.getElementById('js-pop');
      if (pop) pop.style.display = 'none';
    }

    function jsPlay(opt) {
      if (opt.via) { jsStack.push(opt.via); jsNotice = 'tenuki by ' + opt.via.c; }
      jsStack.push(opt.node);
      const sig = jsSignal(opt.node);
      sig.moved = !opt.pass && !opt.ctx;   // J3.2: el contexto no suena a piedra
      sig.tenuki = opt.via ? opt.via.c : null;   // TK: la app inserta sola el tenuki implícito (su color)
      jsRender(sig);
    }

    function jsSetupBoardClick() {
      window._boardClickHandler = (x, y) => {
        if (!jsActive || !jsData) return;
        const m = jsXformInv(String.fromCharCode(97 + x) + String.fromCharCode(97 + y), jsSym);
        const hits = jsOptions(jsNode(), jsShowWhatif).filter(o => !o.pass && !o.ctx && o.m === m);
        if (hits.length === 1) jsPlay(hits[0]);
        else if (hits.length > 1) jsShowPop(hits, x, y);   // J3.1: menú junto al punto
      };
    }

    function jsBack() {
      if (!jsStack.length) return;
      jsStack.pop();
      if (jsStack.length && jsStack[jsStack.length - 1].implicit) jsStack.pop();   // el pase implícito no es una parada
      jsRender(null);
    }
    function jsRestart() { if (!jsData) return; jsStack = []; jsRender(null); }
    function jsRotate() { if (!jsData) return; jsSym = (jsSym + 1) % 8; jsRender(null); }

    function jsUpdateControls() {
      document.getElementById('js-btn-back').disabled = !jsStack.length;
      const nb = document.getElementById('js-btn-nums');
      nb.classList[jsShowNums ? 'add' : 'remove']('active');
      nb.setAttribute('aria-pressed', jsShowNums ? 'true' : 'false');
      const pb = document.getElementById('js-btn-practice'), why = jsData ? jsPracticeBlock(jsStack) : 'Abre un fichero de josekis';
      pb.classList[why ? 'add' : 'remove']('off');
      pb.title = why ? 'Practicar: ' + why : 'Practicar esta rama desde cero en la esquina opuesta';
      const fb = document.getElementById('js-btn-photo'), nLeaves = jsData ? jsCleanLeaves(jsNode(), jsStack).length : 0;
      fb.classList[nLeaves ? 'remove' : 'add']('off');
      fb.title = nLeaves ? 'Foto final: recorre una a una las ' + nLeaves + ' ramas limpias que salen de aquí viendo cómo queda cada una'
        : 'Foto final: no sale ninguna rama limpia de aquí (sin jugadas malas, dudosas, ¿y si…? ni más de un tenuki)';
    }

    function jsInitControls() {
      document.getElementById('js-btn-back').addEventListener('click', jsBack);
      document.getElementById('js-btn-restart').addEventListener('click', jsRestart);
      document.getElementById('js-btn-rotate').addEventListener('click', jsRotate);
      document.getElementById('js-whatif').addEventListener('change', e => { jsShowWhatif = e.target.checked; jsPrefSet('joseki_show_whatif', jsShowWhatif); if (jsData) jsRender(null); });
      // J3.1: check 'all ghosts' y preferencias recordadas
      jsShowWhatif = jsPrefGet('joseki_show_whatif', true);
      jsShowAll = jsPrefGet('joseki_show_all', true);
      document.getElementById('js-whatif').checked = jsShowWhatif;
      document.getElementById('js-allghosts').checked = jsShowAll;
      document.getElementById('js-allghosts').addEventListener('change', e => { jsShowAll = e.target.checked; jsPrefSet('joseki_show_all', jsShowAll); if (jsData) jsRender(null); });
      // JN: números de jugada (recordado como los checks)
      jsShowNums = jsPrefGet('joseki_show_nums', false);
      document.getElementById('js-btn-nums').addEventListener('click', () => { jsShowNums = !jsShowNums; jsPrefSet('joseki_show_nums', jsShowNums); if (jsData) jsRender(null); else jsUpdateControls(); });
      // JP: práctica
      try { const v = localStorage.getItem('joseki_pr_mode'); if (v === 'B' || v === 'W' || v === 'BW') jsPrMode = v; } catch (e) { }
      document.getElementById('js-btn-practice').addEventListener('click', () => {
        if (!jsData) return;
        const why = jsPracticeBlock(jsStack);
        if (why) { jsNotice = why; jsRender(null); return; }
        jsPrStart(jsStack, 'view');
      });
      document.getElementById('js-pr-mode').addEventListener('click', () => {
        jsPrMode = jsPrNextMode(jsPrMode);
        try { localStorage.setItem('joseki_pr_mode', jsPrMode); } catch (e) { }
        if (jsPr) jsPrRepeat(); else jsPrUpdateControls();
      });
      document.getElementById('js-pr-hint').addEventListener('click', jsPrHint);
      document.getElementById('js-pr-pass').addEventListener('click', () => jsPrMove('pass', null));
      document.getElementById('js-pr-repeat').addEventListener('click', jsPrRepeat);
      document.getElementById('js-pr-exit').addEventListener('click', jsPrExit);
      document.getElementById('js-pr-prev').addEventListener('click', () => jsPrGo(-1));
      document.getElementById('js-pr-next').addEventListener('click', () => jsPrGo(1));
      document.getElementById('js-ph-nums').addEventListener('click', () => { jsShowNums = !jsShowNums; jsPrefSet('joseki_show_nums', jsShowNums); if (jsPh) jsPhRender(); });
      // JF: foto final
      jsShowCaps = jsPrefGet('joseki_ph_caps', false);
      document.getElementById('js-btn-photo').addEventListener('click', () => { if (jsData) jsPhStart(); });
      document.getElementById('js-ph-prev').addEventListener('click', () => jsPhGo(-1));
      document.getElementById('js-ph-next').addEventListener('click', () => jsPhGo(1));
      document.getElementById('js-ph-practice').addEventListener('click', () => {
        if (!jsPh) return;
        const st = jsPh.list[jsPh.i], why = jsPracticeBlock(st);
        if (why) { jsPhRender(why); return; }
        jsPrStart(st, 'photo');
      });
      document.getElementById('js-ph-caps').addEventListener('click', () => { jsShowCaps = !jsShowCaps; jsPrefSet('joseki_ph_caps', jsShowCaps); if (jsPh) jsPhRender(); });
      document.getElementById('js-ph-exit').addEventListener('click', jsPhExit);
      // Cierre del menú flotante: pulsar fuera (pointerdown: el clic que lo abre ya pasó) o Escape
      document.addEventListener('pointerdown', e => { const pop = document.getElementById('js-pop'); if (pop && pop.style.display !== 'none' && !pop.contains(e.target)) jsClosePop(); });
      document.addEventListener('keydown', e => { if (e.code === 'Escape') jsClosePop(); });
    }

    // J3: entrada en la pestaña: refresca la lista y, si había un joseki
    // abierto, lo vuelve a pintar (el tablero es compartido con otros modos).
    function jsEnterTab() {
      jsLoadManifest();
      if (jsData) { if (!wgoBoard || boardSize !== 19) initBoard(19); jsRedraw(); }
    }

    // JA: pinta la franja de estado de josekis (visor, práctica y foto).
    const JS_HINT_BUDGET = 56;
    function jsSetHint(stack, tail) {
      const r = jsHintText(jsData.file, jsNamePath(stack), tail.filter(Boolean), JS_HINT_BUDGET);
      const hint = document.getElementById('board-hint');
      hint.textContent = r.text;
      hint.title = r.full;
      hint.className = 'js-hint';
    }

    // ── JP: modos de la pestaña (visor / práctica) ──
    const JS_BARS = { view: 'js-controls', practice: 'js-pr-controls', photo: 'js-ph-controls' };
    function jsShowBar() {
      for (const [k, id] of Object.entries(JS_BARS)) document.getElementById(id).style.display = (jsActive && k === jsMode) ? 'flex' : 'none';
    }
    // Al salir de la pestaña: barras ocultas y la respuesta pendiente de la app
    // cancelada (el tablero es compartido); al volver, jsRedraw la reanuda.
    function jsHideBars() {
      for (const id of Object.values(JS_BARS)) document.getElementById(id).style.display = 'none';
      const hint = document.getElementById('board-hint');   // JA: la franja vuelve a su estilo normal
      if (hint.className === 'js-hint') hint.className = ''; hint.title = '';
      clearTimeout(jsPrTimer); jsPrTimer = null;
      if (jsPr) jsPr.busy = false;
    }
    function jsLeaveModes() {
      clearTimeout(jsPrTimer); jsPrTimer = null;
      jsPr = null; jsPh = null; jsMode = 'view';
      jsShowBar();
    }
    function jsRedraw() {
      if (jsMode === 'practice' && jsPr) jsPrRun(null);
      else if (jsMode === 'photo' && jsPh) jsPhRender();
      else jsRender(null);
    }
    function jsPracticeBlock(stack) {   // '' = se puede practicar; si no, el motivo
      if (!jsIsCleanLeaf(stack)) return 'solo al final de una rama limpia (sin jugadas malas, dudosas, ¿y si…? ni más de un tenuki)';
      if (jsOverlaps(stack, jsSym)) return 'rama demasiado grande: en la esquina opuesta chocaría con la referencia';
      return '';
    }
    // Posición de una rama en la orientación t (WGo.Game aplica las capturas).
    function jsReplay(stack, t) {
      const game = new WGo.Game(19, 'NONE', true, false);
      let lastCaptured = false;
      for (const n of stack) {
        lastCaptured = false;
        if (n.ctx) {
          for (const c of ['B', 'W']) for (const m of (n.ctx[c] || [])) { const p = jsXy(jsXform(m, t)); game.setStone(p.x, p.y, c === 'B' ? WGo.B : WGo.W); }
          continue;
        }
        if (n.m === 'pass') continue;
        const p = jsXy(jsXform(n.m, t));
        lastCaptured = capturedAny(game.play(p.x, p.y, n.c === 'B' ? WGo.B : WGo.W));
      }
      return { pos: game.getPosition(), lastCaptured };
    }
    // JD: flip = por el otro lado de la diagonal; miss = ha habido algún fallo o pista; saved = ya anotada (js/joseki_daily.js).
    function jsPrSet(stack, from) {
      jsPr = { stack: stack.slice(), idx: 0, hint: 0, done: false, busy: false, bad: false, wrongAt: null, notice: '', from, flip: false, miss: false, saved: false };
      jsMode = 'practice';
    }
    // Orientación de la esquina de práctica.
    function jsPrSym() { const tp = jsOppSym(jsSym); return jsPr.flip ? jsMirrorSym(tp, jsPr.stack) : tp; }
    function jsPrStart(stack, from) {
      jsPrSet(stack, from);
      jsClosePop();
      jsShowBar();
      jsPrRun(null);
    }
    function jsPrMine(c) { return jsPr.from === 'review' || jsPrMode.includes(c); }   // JD: en los del día, los dos colores
    // Avanza lo que no le toca a Victor: los contextos se colocan solos al
    // instante y las jugadas del otro color las hace la app tras 400 ms (como el
    // oponente en los problemas). Se para en su turno o al completar la rama.
    function jsPrRun(sig) {
      clearTimeout(jsPrTimer); jsPrTimer = null;
      const st = jsPr.stack;
      while (jsPr.idx < st.length && st[jsPr.idx].ctx) jsPr.idx++;
      if (jsPr.idx >= st.length) {
        if (!jsPr.done) { jsPr.done = true; if (jsPr.from === 'review') jdDone(jsPr); sig = Object.assign({}, sig, { end: true }); }
        jsPr.busy = false;
        jsPrRender(sig);
        return;
      }
      const n = st[jsPr.idx];
      if (jsPrMine(n.c)) { jsPr.busy = false; jsPrRender(sig); return; }
      jsPr.busy = true;
      jsPrRender(sig);
      jsPrTimer = setTimeout(() => {
        jsPrTimer = null;
        if (!jsPr || jsMode !== 'practice') return;
        jsPr.busy = false; jsPr.idx++;
        if (n.m === 'pass') jsPr.notice = 'tenuki ' + (n.c === 'B' ? '●' : '○');
        jsPrRun({ moved: n.m !== 'pass', tenuki: n.m === 'pass' ? n.c : null });
      }, 400);
    }
    // Jugada de Victor en la esquina de práctica (m en coordenadas del fichero,
    // o 'pass' con el botón de tenuki). at = {x, y} en pantalla para la marca de error.
    function jsPrMove(m, at) {
      if (!jsPr || jsMode !== 'practice' || jsPr.done || jsPr.busy) return;
      let r = jsPrCheck(jsPr.stack, jsPr.idx, m);
      if (r !== 'ok' && m !== 'pass' && jsSymmetricUntil(jsPr.stack, jsPr.idx)) {   // JD1: por el otro lado vale igual, si cabe
        const tp = jsPrSym(), tm = jsMirrorSym(tp, jsPr.stack), r2 = jsPrCheck(jsPr.stack, jsPr.idx, jsXformInv(jsXform(m, tp), tm));
        if (r2 !== 'wrong' && !jsOverlaps(jsPr.stack, jsSym, tm)) { r = r2; if (r2 === 'ok') jsPr.flip = !jsPr.flip; }
      }
      if (r !== 'ok') jsPr.miss = true;
      if (r === 'ok') { jsPr.bad = false; jsPr.wrongAt = null; jsPr.idx++; jsPrRun({ moved: m !== 'pass' }); return; }
      if (r === 'later') { jsPr.bad = false; jsPr.wrongAt = null; jsPr.notice = 'esa va más tarde'; jsPrRender(null); return; }
      jsPr.bad = true; jsPr.wrongAt = at;
      jsPr.notice = m === 'pass' ? 'ahora no es tenuki' : 'esa no está en la rama';
      jsPrRender({ bad: true });
    }
    // Pista progresiva: cada pulsación numera una jugada más de Victor en la referencia.
    function jsPrHint() {
      if (!jsPr || jsMode !== 'practice' || jsPr.done) return;
      const st = jsPr.stack;
      let j = Math.max(jsPr.hint, jsPr.idx);
      while (j < st.length && (st[j].ctx || !jsPrMine(st[j].c))) j++;
      if (j >= st.length) return;
      jsPr.hint = j + 1; jsPr.miss = true;
      if (st[j].m === 'pass') jsPr.notice = 'pista: la jugada ' + jsMoveNumberAt(st, j) + ' es tenuki';
      jsPrRender(null);
    }
    // JA: siguiente rama practicable (sin choque) en la dirección d, o -1.
    function jsPrFind(d) {
      if (!jsPh) return -1;
      for (let j = jsPh.i + d; j >= 0 && j < jsPh.list.length; j += d) if (!jsPracticeBlock(jsPh.list[j])) return j;
      return -1;
    }
    function jsPrGo(d) {
      if (jsPr && jsPr.from === 'review') { jdNext(); return; }   // JD
      if (!jsPr || jsPr.from !== 'photo' || !jsPh) return;
      const j = jsPrFind(d);
      if (j < 0) return;
      const skipped = Math.abs(j - jsPh.i) - 1;
      jsPh.i = j;
      jsPrStart(jsPh.list[j], 'photo');
      if (skipped) { jsPr.notice = skipped === 1 ? 'saltada 1 rama que no se puede practicar' : 'saltadas ' + skipped + ' ramas que no se pueden practicar'; jsPrRender(null); }
    }
    function jsPrRepeat() {
      if (!jsPr) return;
      const { miss, saved } = jsPr;
      jsPrSet(jsPr.stack, jsPr.from);
      jsPr.miss = miss; jsPr.saved = saved;   // JD: empezar de nuevo no borra el fallo
      jsPrRun(null);
    }
    // Salir de la práctica: vuelve a donde se entró (visor o foto final).
    function jsPrExit() {
      if (!jsPr) return;
      if (jsPr.from === 'review') { jdExit(); return; }   // JD
      const from = jsPr.from;
      clearTimeout(jsPrTimer); jsPrTimer = null;
      jsPr = null;
      if (from === 'photo' && jsPh) { jsMode = 'photo'; jsShowBar(); jsPhRender(); return; }
      jsLeaveModes();
      jsRender(null);
    }

    // ── JF: foto final ──
    function jsPhStart() {
      const list = jsCleanLeaves(jsNode(), jsStack);
      if (!list.length) { jsNotice = 'no sale ninguna rama limpia de aquí'; jsRender(null); return; }
      jsPh = { list, i: 0 };
      jsMode = 'photo';
      jsClosePop();
      jsShowBar();
      jsPhRender();
    }
    function jsPhGo(d) {
      if (!jsPh) return;
      const i = jsPh.i + d;
      if (i < 0 || i >= jsPh.list.length) return;   // no vuelve a empezar
      jsPh.i = i;
      jsPhRender();
    }
    // Salir: el visor queda con la rama que se estaba viendo desplegada.
    function jsPhExit() {
      if (!jsPh) return;
      jsStack = jsPh.list[jsPh.i].slice();
      jsLeaveModes();
      jsRender(null);
    }
    // Aviso ⤳● / ⤳○ de que en la rama hay tenuki y de quién (foto y práctica); no dice cuándo.
    function jsPaintTenuki(id, st) {
      const tk = jsTenukis(st), te = document.getElementById(id);
      te.style.display = tk.length ? '' : 'none';
      te.textContent = tk.map(c => '⤳' + (c === 'B' ? '●' : '○')).join(' ');
      te.title = tk.length ? 'Tenuki en esta rama: ' + tk.map(c => (c === 'B' ? 'negras' : 'blancas')).join(', ') + ' juegan en otro sitio' : '';
    }
    function jsPhRender(notice) {
      if (!jsPh || !wgoBoard) return;
      const st = jsPh.list[jsPh.i], t = jsSym;
      clearBoard();
      const r = jsReplay(st, t);
      const at = (x, y) => { const v = r.pos.get(x, y); return v === WGo.B ? 1 : v === WGo.W ? -1 : 0; };
      for (let x = 0; x < 19; x++) for (let y = 0; y < 19; y++) { const v = at(x, y); if (v) wgoBoard.addObject({ x, y, c: v }); }
      if (jsShowCaps) {   // capturadas: su última jugada, si el punto ha quedado vacío
        const onBoard = (m, c) => { const p = jsXy(jsXform(m, t)); return at(p.x, p.y) === (c === 'B' ? 1 : -1); };
        for (const o of jsCaptured(st, onBoard)) {
          const p = jsXy(jsXform(o.m, t));
          if (!at(p.x, p.y)) wgoBoard.addObject({ x: p.x, y: p.y, c: o.c === 'B' ? 1 : -1, type: 'outline', _cap: true });
        }
      }
      document.getElementById('comment-box').textContent = '';
      document.getElementById('board-wrap').classList.remove('board-ok', 'board-bad', 'board-choice');
      if (jsShowNums) {   // JA: números también en la foto (mismo componente y preferencia que el visor)
        const onBoard = (m, c) => { const p = jsXy(jsXform(m, t)); return at(p.x, p.y) === (c === 'B' ? 1 : -1); };
        jsDrawNumbers(jsNumbers(st, onBoard), t, at);
      }
      jsSetHint(st, ['Final position', notice]);
      window._boardClickHandler = () => { };   // la foto no se toca
      // Barra
      document.getElementById('js-ph-count').textContent = (jsPh.i + 1) + '/' + jsPh.list.length;
      document.getElementById('js-ph-prev').disabled = jsPh.i === 0;
      document.getElementById('js-ph-next').disabled = jsPh.i === jsPh.list.length - 1;
      const sente = jsSente(st), se = document.getElementById('js-ph-sente');
      const col = c => (c === 'B' ? 'negras' : 'blancas');
      se.textContent = '⚑' + (sente === 'B' ? '●' : '○');
      se.title = 'Sente: ' + col(sente) + '. La última jugada de la rama fue de ' + col(sente === 'B' ? 'W' : 'B')
        + ', así que ' + col(sente) + ' tienen la iniciativa y pueden jugar donde quieran';
      jsPaintTenuki('js-ph-tenuki', st);
      const nb = document.getElementById('js-ph-nums');
      nb.classList[jsShowNums ? 'add' : 'remove']('active');
      nb.setAttribute('aria-pressed', jsShowNums ? 'true' : 'false');
      const why = jsPracticeBlock(st), pb = document.getElementById('js-ph-practice');
      pb.classList[why ? 'add' : 'remove']('off');
      pb.title = why ? 'Practicar: ' + why : 'Practicar esta rama desde cero en la esquina opuesta';
      const cb = document.getElementById('js-ph-caps');
      cb.classList[jsShowCaps ? 'add' : 'remove']('active');
      cb.setAttribute('aria-pressed', jsShowCaps ? 'true' : 'false');
    }
    function jsPrRender(sig) {
      if (!jsPr || !wgoBoard) return;
      const t = jsSym, tp = jsPrSym(), st = jsPr.stack, day = jsPr.from === 'review';
      clearBoard();
      const ref = jsReplay(st, t), pr = jsReplay(st.slice(0, jsPr.idx), tp);
      const at = (x, y) => { const v = ref.pos.get(x, y) || pr.pos.get(x, y); return v === WGo.B ? 1 : v === WGo.W ? -1 : 0; };
      for (let x = 0; x < 19; x++) for (let y = 0; y < 19; y++) { const v = at(x, y); if (v) wgoBoard.addObject({ x, y, c: v }); }
      // Última jugada hecha en la esquina de práctica
      let last = null;
      for (let i = 0; i < jsPr.idx; i++) if (!st[i].ctx) last = st[i];
      if (last && last.m !== 'pass') { const p = jsXy(jsXform(last.m, tp)); wgoBoard.addObject({ x: p.x, y: p.y, type: 'CR' }); }
      // Pista: números (mismo componente que el visor) sobre la referencia
      const hints = [];
      for (let i = jsPr.idx; i < Math.min(jsPr.hint, st.length); i++) {
        const n = st[i];
        if (!n.ctx && n.m !== 'pass' && jsPrMine(n.c)) hints.push({ m: n.m, n: jsMoveNumberAt(st, i) });
      }
      jsDrawNumbers(hints, t, at);
      if (jsPr.wrongAt) wgoBoard.addObject({ x: jsPr.wrongAt.x, y: jsPr.wrongAt.y, type: 'MA', c: '#d45030' });
      document.getElementById('comment-box').textContent = '';
      const bw = document.getElementById('board-wrap');
      bw.classList.remove('board-ok', 'board-bad', 'board-choice');
      if (sig && sig.tenuki) playSound(tenukiSfx(sig.tenuki));   // TK: la app hace tenuki (su color)
      if (sig && sig.moved) playStoneSound(pr.lastCaptured);
      if (jsPr.bad) bw.classList.add('board-bad');
      else if (jsPr.done) bw.classList.add('board-ok');
      if (sig && sig.bad) playSound('wrong');
      else if (sig && sig.end) playSound('right');
      jsSetHint(st, [day ? '' : 'Practice ' + (jsPrMode === 'B' ? '●' : jsPrMode === 'W' ? '○' : '●○'), !jsPr.done ? '' : !day ? 'Completed' : jsPr.miss ? '✗ con fallos' : '✓ limpio', jsPr.notice]);
      jsPr.notice = '';
      window._boardClickHandler = (x, y) => {
        if (!jsActive || jsMode !== 'practice' || !jsPr || jsPr.done || jsPr.busy) return;
        if (at(x, y)) return;   // punto ocupado (referencia o práctica): nada
        jsPrMove(jsXformInv(String.fromCharCode(97 + x) + String.fromCharCode(97 + y), tp), { x, y });
      };
      jsPrUpdateControls();
    }
    function jsPrUpdateControls() {
      document.getElementById('js-pr-mode').textContent = jsPrMode === 'B' ? '●' : jsPrMode === 'W' ? '○' : '●○';
      // JA: viniendo de la foto final, ◀ ▶ recorren las ramas sin volver a la foto
      const nav = !!jsPr && jsPr.from === 'photo' && !!jsPh;
      const day = !!jsPr && jsPr.from === 'review', next = document.getElementById('js-pr-next');   // JD: los del día: cuántos van y ▶ al completar
      for (const [id, on] of [['js-pr-prev', nav], ['js-pr-count', nav || day], ['js-pr-next', nav || (day && jsPr.done)], ['js-pr-mode', !day]]) document.getElementById(id).style.display = on ? '' : 'none';
      next.title = !day ? 'Practicar la rama limpia siguiente' : jdLeft() ? 'Siguiente joseki' : 'Hecho: volver a Review';
      if (day) { document.getElementById('js-pr-count').textContent = jdLabel(jsPr); next.disabled = false; }
      if (nav) {
        document.getElementById('js-pr-count').textContent = (jsPh.i + 1) + '/' + jsPh.list.length;
        document.getElementById('js-pr-prev').disabled = jsPrFind(-1) < 0;
        document.getElementById('js-pr-next').disabled = jsPrFind(1) < 0;
      }
      jsPaintTenuki('js-pr-tenuki', jsPr ? jsPr.stack : []);
      const idle = !!jsPr && !jsPr.done;
      document.getElementById('js-pr-hint').disabled = !idle;
      document.getElementById('js-pr-pass').disabled = !idle;
    }

    // ══ IA3: JUGAR CONTRA LA IA (WORKPLAN_IA.md) ══
    // El motor vive en el servidor (/ai/move, /ai/score; ai_engines.py). Aquí: la
    // partida en curso (localStorage, solo este dispositivo), las reglas locales con
    // WGo.Game (una jugada ilegal no se envía) y el alta en ai_games al terminar.

    // ── IA3: funciones puras (extract_ai.py las extrae para test_ai.js; sin DOM ni estado global) ──
    const AI_COLS = 'ABCDEFGHJKLMNOPQRST';   // GTP: columnas sin la I
    // Piedras de handicap (vista de negras): 2 = esquinas opuestas, 3 añade abajo-derecha, etc.
    const AI_HC_STONES = {
      2: ['D4', 'Q16'], 3: ['D4', 'Q16', 'Q4'], 4: ['D4', 'Q16', 'Q4', 'D16'],
      5: ['D4', 'Q16', 'Q4', 'D16', 'K10'], 6: ['D4', 'Q16', 'Q4', 'D16', 'D10', 'Q10'],
      7: ['D4', 'Q16', 'Q4', 'D16', 'D10', 'Q10', 'K10'], 8: ['D4', 'Q16', 'Q4', 'D16', 'D10', 'Q10', 'K4', 'K16'],
      9: ['D4', 'Q16', 'Q4', 'D16', 'D10', 'Q10', 'K4', 'K16', 'K10'],
    };
    function aiToGtp(x, y) { return AI_COLS[x] + (19 - y); }
    function aiFromGtp(v) {
      if (typeof v !== 'string' || !v || v === 'pass') return null;
      const x = AI_COLS.indexOf(v[0]), n = parseInt(v.slice(1), 10);
      return (x < 0 || !(n >= 1 && n <= 19) || String(n) !== v.slice(1)) ? null : { x, y: 19 - n };
    }
    function aiSgfCoord(v) { const p = aiFromGtp(v); return p ? String.fromCharCode(97 + p.x) + String.fromCharCode(97 + p.y) : ''; }
    function aiHandicapStones(n) { return (AI_HC_STONES[n] || []).slice(); }
    // Etiqueta de un nivel. labels = etiquetas que publica el servidor para los motores extra
    // ({'gnugo:10': 'GNU Go 10'}); sin ella, un motor extra se ve como 'gnugo 10'.
    function aiLevelName(level, labels) {
      const s = String(level || '');
      if (labels && Object.prototype.hasOwnProperty.call(labels, s) && labels[s]) return String(labels[s]);
      if (aiIsHumanLevel(s)) return 'Humano';
      if (aiIsExtraLevel(s)) return s.replace(':', ' ');
      const lv = s.split(':').pop();
      if (lv === 'max') return 'Máximo';
      const m = /^rank_(\d+)([kd])$/.exec(lv);
      return m ? m[1] + m[2] : lv;
    }
    // Fuerza aproximada de un motor extra que publica el servidor ({'gnugo:10': '~7k'}), o null.
    function aiLevelStrength(level, strengths) {
      const s = String(level || '');
      return strengths && Object.prototype.hasOwnProperty.call(strengths, s) && strengths[s] ? String(strengths[s]) : null;
    }
    function aiStrengthText(strength) { return strength ? '≈ ' + String(strength).replace(/^~\s*/, '') : ''; }   // '~7k' -> '≈ 7k'
    // Motores rivales extra (GNU Go, Fuego…; ai_engines.json en el servidor): todo nivel
    // 'motor:nivel' que no sea de KataGo. Un solo nivel cada uno; no cuentan para superar niveles.
    function aiIsExtraLevel(level) {
      const s = String(level || '');
      return /^[a-z0-9]+:[a-z0-9_]+$/.test(s) && !s.startsWith('katago:') && !aiIsHumanLevel(s);
    }
    // Partida contra otro humano en el mismo tablero: no es un motor, no cuenta en las estadísticas.
    // Se guarda como si el jugador llevara negras: score con signo desde negras, resign_me = abandonan
    // negras, resign_ai = abandonan blancas (así RE[] del SGF y el servidor no cambian).
    const AI_HUMAN_LEVEL = 'human:local';
    function aiIsHumanLevel(level) { return String(level || '').startsWith('human:'); }
    function aiHumanResultText(endType, score) {
      if (endType === 'resign_me') return 'Blancas ganan por abandono';
      if (endType === 'resign_ai') return 'Negras ganan por abandono';
      const s = String(Math.abs(score)).replace('.', ',');
      return score > 0 ? `Negras ganan por ${s}` : score < 0 ? `Blancas ganan por ${s}` : 'Empate';
    }
    // Filas extra de la rejilla: los motores que publica el servidor (en su orden) y después,
    // ordenados, los que solo aparecen en partidas guardadas (motor ya retirado o sin conexión).
    function aiExtraLevels(games, serverLevels) {
      const out = [], old = [];
      for (const lv of serverLevels || []) if (aiIsExtraLevel(lv) && !out.includes(lv)) out.push(lv);
      for (const g of games || []) {
        if (!g.deleted && aiIsExtraLevel(g.ai_level) && !out.includes(g.ai_level) && !old.includes(g.ai_level)) old.push(g.ai_level);
      }
      return out.concat(old.sort());
    }
    function aiDefaultLevels() {
      const out = [];
      for (let k = 20; k >= 1; k--) out.push(`katago:rank_${k}k`);
      for (let d = 1; d <= 9; d++) out.push(`katago:rank_${d}d`);
      out.push('katago:max');
      return out;
    }
    // Configuración de una partida nueva. handicap 0..9; holder 'me'|'ai' (quien lleva el
    // handicap juega con negras); myColor solo cuenta en igualadas. Handicap 1 = negras sin
    // piedras y komi 0,5. Igualada: komi 6,5 japonesas / 7,5 chinas. game.handicap queda con
    // signo desde el jugador: +N recibe, -N da.
    function aiNewGame({ level, handicap, holder, myColor, rules }) {
      const h = Math.max(0, Math.min(9, handicap | 0));
      const r = rules === 'chinese' ? 'chinese' : 'japanese';
      const g = { level, rules: r, moves: [], status: 'playing' };
      if (h >= 1) {
        g.my_color = holder === 'ai' ? 'W' : 'B';
        g.handicap = holder === 'ai' ? -h : h;
        g.komi = 0.5;
        g.hc_stones = h >= 2 ? aiHandicapStones(h) : [];
      } else {
        g.my_color = myColor === 'W' ? 'W' : 'B';
        g.handicap = 0;
        g.komi = r === 'chinese' ? 7.5 : 6.5;
        g.hc_stones = [];
      }
      return g;
    }
    function aiToPlay(game) {
      const m = game.moves;
      if (!m.length) return game.hc_stones.length >= 2 ? 'W' : 'B';
      return m[m.length - 1][0] === 'B' ? 'W' : 'B';
    }
    // Atrás: nº de jugadas que quedan tras deshacer la última jugada propia y todo lo posterior
    // (la respuesta de la IA). null si no hay ninguna jugada propia que deshacer.
    function aiUndoLength(game) {
      for (let i = game.moves.length - 1; i >= 0; i--) if (game.moves[i][0] === game.my_color) return i;
      return null;
    }
    function aiTwoPasses(game) {
      const m = game.moves;
      return m.length >= 2 && m[m.length - 1][1] === 'pass' && m[m.length - 2][1] === 'pass';
    }
    // Score con signo desde el jugador a partir del score de blancas del motor. Quien abandona
    // pierde siempre: si la estimación dice lo contrario, derrota mínima (±0,5).
    function aiMyScore(endType, scoreWhite, myColor) {
      let s = myColor === 'W' ? scoreWhite : -scoreWhite;
      s = Math.round(s * 10) / 10 || 0;
      if (endType === 'resign_me' && !(s < 0)) s = -0.5;
      if (endType === 'resign_ai' && !(s > 0)) s = 0.5;
      return s;
    }
    function aiResultString(endType, score, myColor) {
      const other = myColor === 'B' ? 'W' : 'B';
      if (endType === 'resign_me') return other + '+R';
      if (endType === 'resign_ai') return myColor + '+R';
      if (score === 0) return '0';
      return (score > 0 ? myColor : other) + '+' + Math.abs(score);
    }
    function aiSgfText(s) { return String(s).replace(/\\/g, '\\\\').replace(/]/g, '\\]'); }
    function aiBuildSgf(game, { endType, score, date, myName, aiName }) {
      const pb = game.my_color === 'B' ? myName : aiName, pw = game.my_color === 'B' ? aiName : myName;
      let s = `(;GM[1]FF[4]CA[UTF-8]AP[TsumeVault]SZ[19]KM[${game.komi}]RU[${game.rules === 'chinese' ? 'Chinese' : 'Japanese'}]`;
      if (game.hc_stones.length) s += `HA[${game.hc_stones.length}]AB` + game.hc_stones.map(v => `[${aiSgfCoord(v)}]`).join('');
      s += `DT[${aiSgfText(date)}]PB[${aiSgfText(pb)}]PW[${aiSgfText(pw)}]RE[${aiResultString(endType, score, game.my_color)}]`;
      const tc = game.tc && game.tc.type !== 'none' ? game.tc : null;   // RL1: sistema de tiempo y tiempos por jugada
      if (tc) s += `TM[${tc.main}]OT[${tcSgfOT(tc)}]`;
      game.moves.forEach(([c, v], i) => {
        s += `;${c}[${v === 'pass' ? '' : aiSgfCoord(v)}]`;
        const rec = game.tlog && game.tlog[i];
        if (rec && c === game.my_color) s += tcMoveProps(c, rec);
      });
      return s + ')';
    }
    // IA4: estadísticas (Excel de Victor). Para superar niveles solo cuentan partidas con nivel
    // humano de KataGo ('katago:rank_*'); 'max' queda fuera y los motores extra solo tienen su fila
    // en la rejilla. Índice de rango: 20k=0 … 1k=19, 1d=20 … 9d=28.
    function aiRankIdx(level) {
      const m = /^katago:rank_(\d+)([kd])$/.exec(String(level || ''));
      if (!m) return null;
      const n = parseInt(m[1], 10);
      if (m[2] === 'k') return n >= 1 && n <= 20 ? 20 - n : null;
      return n >= 1 && n <= 9 ? 19 + n : null;
    }
    function aiRankLevel(i) { return i < 20 ? `katago:rank_${20 - i}k` : `katago:rank_${i - 19}d`; }
    // Rejilla nivel × handicap: celdas "i|h" (i = índice de rango) o "motor:nivel|h" (motores extra)
    // con nº de partidas y media de score (h con signo: + recibo).
    function aiGrid(games) {
      const cells = {};
      for (const g of games) {
        if (g.deleted) continue;
        const i = aiRankIdx(g.ai_level);
        const row = i != null ? i : aiIsExtraLevel(g.ai_level) ? g.ai_level : null;
        if (row == null) continue;
        const k = row + '|' + g.handicap, c = cells[k] || (cells[k] = { n: 0, sum: 0, avg: 0 });
        c.n++; c.sum += g.score; c.avg = Math.round(c.sum / c.n * 10) / 10;
      }
      return cells;
    }
    function aiCellGreen(cells, i, h) { const c = cells[i + '|' + h]; return !!(c && c.avg > 0); }
    // Casilla sin jugar "dada por superada": hay una más difícil de la misma fila en verde
    // (más difícil = recibir menos / dar más = h menor).
    function aiCellImplied(cells, i, h) { for (let x = -9; x < h; x++) if (aiCellGreen(cells, i, x)) return true; return false; }
    // Filas que se ocultan en la rejilla por no interesar: las que ya se ganan dando 9 (casilla −9 en
    // verde), también las doradas (TVREQ-43: ganar dando 9 ya supera su handicap) y las de motores extra
    // ('motor:nivel'); y las de KataGo a más de 3 rangos por encima del rango más fuerte con alguna casilla
    // en verde, si no tienen partidas, salvo las de keep (las de borde dorado). Nunca el nivel objetivo t.
    // Devuelve índices de rango y, para los motores extra, su nivel.
    function aiHiddenRows(cells, t, keep) {
      let best = -1;
      const played = new Set(), extra = [];
      for (const k of Object.keys(cells)) {
        const r = k.slice(0, k.lastIndexOf('|'));
        if (!/^\d+$/.test(r)) { if (!extra.includes(r)) extra.push(r); continue; }
        const i = Number(r);
        played.add(i);
        if (cells[k].avg > 0 && i > best) best = i;
      }
      const out = [];
      for (let i = 0; i <= 28; i++) {
        if (i === t) continue;
        if (aiCellGreen(cells, i, -9) || (!(keep && keep.has(i)) && best >= 0 && i > best + 3 && !played.has(i))) out.push(i);
      }
      for (const lv of extra.sort()) if (aiCellGreen(cells, lv, -9)) out.push(lv);
      return out;
    }
    // Handicap que corresponde contra el rival i para superar el nivel objetivo t (+ recibo).
    function aiHcRequired(i, t) { return i - t; }
    // Diagonal de handicaps para superar el nivel t: cada rival i ≠ t con |h| ≤ 9 está superado
    // si alguna casilla de su fila con h ≤ h requerido está en verde.
    function aiHandicapStatus(cells, t) {
      const out = [];
      for (let i = 0; i <= 28; i++) {
        if (i === t) continue;
        const hReq = aiHcRequired(i, t);
        if (Math.abs(hReq) > 9) continue;
        let done = false;
        for (let h = -9; h <= hReq && !done; h++) if (aiCellGreen(cells, i, h)) done = true;
        out.push({ i, hReq, done });
      }
      return out;
    }
    // Reglas de cierre por defecto: puntos de control sobre TODAS las partidas igualadas del nivel,
    // en orden. Las primeras se evalúan solo al llegar exactamente a n partidas; la última, de n en
    // adelante. Cierra si % victorias ≥ pct y media > avg. Un nivel cerrado no se reabre.
    const AI_CLOSE_RULES = [{ n: 3, pct: 100, avg: 100 }, { n: 5, pct: 80, avg: 15 }, { n: 12, pct: 75, avg: 0.5 }];
    function aiLadder(games, rules) {
      const byLvl = {};
      for (const g of games) {
        if (g.deleted || g.handicap !== 0) continue;
        const i = aiRankIdx(g.ai_level);
        if (i != null) (byLvl[i] = byLvl[i] || []).push(g);
      }
      const out = [];
      for (const i of Object.keys(byLvl).map(Number).sort((a, b) => a - b)) {
        const seq = byLvl[i].slice().sort((a, b) => (a.played_at < b.played_at ? -1 : a.played_at > b.played_at ? 1 : 0));
        let wins = 0, sum = 0, closed = null;
        seq.forEach((g, k) => {
          wins += g.score > 0 ? 1 : 0; sum += g.score;
          const n = k + 1, pct = wins / n * 100, avg = sum / n;
          if (closed) return;
          rules.forEach((r, ri) => {
            if (closed) return;
            const at = ri < rules.length - 1 ? n === r.n : n >= r.n;
            if (at && pct >= r.pct && avg > r.avg) closed = { rule: ri, at: n };
          });
        });
        out.push({ i, n: seq.length, wins, winrate: Math.round(wins / seq.length * 100), avg: Math.round(sum / seq.length * 10) / 10, closed });
      }
      return out;
    }
    // AN2: análisis de partidas en el visor de Games. Solo 19×19 con piedras iniciales negras
    // (partidas normales o con handicap 2..9). stones: piedras iniciales {x,y,c} (c 1 negras, -1
    // blancas); moves: [{c, x, y}] con x undefined = pase. Devuelve {ok, body} o {ok:false, reason}.
    function anPosition(size, stones, moves, sgfText) {
      if (size !== 19) return { ok: false, reason: 'solo tableros de 19×19' };
      if (stones.some(s => s.c !== 1)) return { ok: false, reason: 'posición con piedras blancas iniciales' };
      if (stones.length === 1 || stones.length > 9) return { ok: false, reason: 'posición inicial no soportada' };
      const km = /KM\[([^\]]*)\]/.exec(sgfText || ''), ru = /RU\[([^\]]*)\]/.exec(sgfText || '');
      let komi = km ? parseFloat(km[1]) : NaN;
      if (!Number.isFinite(komi)) komi = stones.length ? 0.5 : 6.5;
      komi = Math.max(-50, Math.min(50, Math.round(komi * 2) / 2));
      const rules = ru && /chin|aga|nz|tromp/i.test(ru[1]) ? 'chinese' : 'japanese';
      return { ok: true, body: {
        rules, komi,
        handicap_stones: stones.map(s => aiToGtp(s.x, s.y)),
        moves: moves.map(m => [m.c === 1 ? 'B' : 'W', m.x === undefined ? 'pass' : aiToGtp(m.x, m.y)]),
      } };
    }
    // Errores a partir de la gráfica: whiteLeads[i] = ventaja de blancas antes de la jugada i
    // (i = 0..n). Pérdida de la jugada i = cuánto empeora la ventaja de quien la hizo.
    function anMistakes(whiteLeads, moves, minLoss) {
      const out = [];
      for (let i = 0; i < moves.length && i + 1 < whiteLeads.length; i++) {
        if (whiteLeads[i] == null || whiteLeads[i + 1] == null) continue;   // AN3: tramo aún sin calcular
        const sign = moves[i][0] === 'B' ? -1 : 1;
        const loss = Math.round((sign * whiteLeads[i] - sign * whiteLeads[i + 1]) * 10) / 10;
        if (loss >= minLoss) out.push({ i: i + 1, color: moves[i][0], loss });
      }
      return out;
    }
    // Errores repetidos en el mismo punto: un error es "repetido" si la jugada anterior del mismo
    // color (dos antes) también fue error y KataGo sugería el mismo punto en las dos (en cadena; cada
    // color por separado; un pase no es un punto). mistakes: salida de anMistakes; best: {nº: vértice}
    // con las sugerencias conocidas. Devuelve Map nº del error repetido -> nº del error anterior.
    function anRepeatedMistakes(mistakes, best) {
      const isErr = new Set(mistakes.map(m => m.i)), out = new Map();
      for (const m of mistakes) {
        const p = m.i - 2, b = best && best[m.i];
        if (p >= 1 && isErr.has(p) && b && b !== 'pass' && best[p] === b) out.set(m.i, p);
      }
      return out;
    }
    // Ventaja v vista desde persp. En mis partidas (mine): «Tu ventaja: −2.4», con signo. En las demás se nombra a quien
    // va por delante, siempre en positivo: «Ventaja blancas: +12.5» (con ±0 se queda el color de persp).
    function anAdvText(v, persp, mine) {
      const fmt = (v > 0 ? '+' : v < 0 ? '−' : '±') + Math.abs(v);
      if (mine) return { who: 'Tu ventaja', val: fmt };
      const color = v >= 0 ? persp : persp === 'B' ? 'W' : 'B';
      return { who: 'Ventaja ' + (color === 'B' ? 'negras' : 'blancas'), val: v ? '+' + Math.abs(v) : '±0' };
    }
    // Texto bajo la gráfica para la jugada actual cur (null = fuera de la línea principal):
    // lo que ganó o perdió quien la hizo y la ventaja tras ella, desde persp ('B' negras o el jugador).
    function anGraphCaption(whiteLeads, moves, persp, cur, mine) {
      const fmt = (v) => (v > 0 ? '+' : v < 0 ? '−' : '±') + Math.abs(v);
      const sg = persp === 'B' ? -1 : 1;
      if (cur == null) return 'Fuera de la línea principal';
      if (whiteLeads[cur] == null || (cur > 0 && whiteLeads[cur - 1] == null)) return `Jugada ${cur} · calculando…`;   // AN3
      const a = anAdvText(Math.round(sg * whiteLeads[cur] * 10) / 10, persp, mine), adv = `${a.who}: ${a.val}`;
      if (cur === 0 || cur > moves.length) return 'Inicio · ' + adv;
      const mc = moves[cur - 1][0], ms = mc === 'B' ? -1 : 1;
      const d = Math.round((ms * whiteLeads[cur] - ms * whiteLeads[cur - 1]) * 10) / 10;
      const tag = d <= -10 ? ' (error grave)' : d <= -5 ? ' (error)' : '';
      return `Jugada ${cur} · ${mc === 'B' ? 'negras' : 'blancas'}: ${fmt(d)}${tag} · ${adv}`;
    }
    // Ficha de la partida: propiedades del nodo raíz del SGF ({PB: 'Lee', KM: '6.5', ...}).
    // Respeta los ']' escapados (\]); solo lee hasta el primer ';' fuera de corchetes tras la raíz.
    function anSgfRootProps(sgf) {
      const out = {}, t = String(sgf || '');
      let i = t.indexOf(';');
      if (i < 0) return out;
      i++;
      let key = '';
      while (i < t.length) {
        const ch = t[i];
        if (ch === ';' || ch === '(' || ch === ')') break;
        if (/[A-Za-z]/.test(ch)) { key += ch; i++; continue; }
        if (ch === '[') {
          let v = ''; i++;
          while (i < t.length && t[i] !== ']') { if (t[i] === '\\' && i + 1 < t.length) i++; v += t[i]; i++; }
          i++;
          const k = key.replace(/[a-z]/g, '');
          if (k) { if (out[k] == null) out[k] = v.trim(); else out[k] += ', ' + v.trim(); }
          // varios valores seguidos ([a][b]) comparten la clave
          if (t[i] !== '[') key = '';
          continue;
        }
        i++;
      }
      return out;
    }
    // Tiempo principal: el SGF lo da en segundos; si no es un número, ya viene escrito.
    function anTimeText(tm) {
      const n = Number(tm);
      if (!/^\s*\d+(\.\d+)?\s*$/.test(tm)) return tm;
      if (n < 60 || n % 60) return `${n} s`;
      return [n >= 3600 && `${Math.floor(n / 3600)} h`, n % 3600 && `${n % 3600 / 60} min`].filter(Boolean).join(' ');
    }
    // Filas legibles de la ficha: [[etiqueta, valor], ...] solo con lo que el SGF trae.
    function anGameInfoRows(p, nMoves) {
      const rows = [], who = (n, r) => [n, r].filter(Boolean).join(' · ');
      const res = (re) => {
        const m = /^([BW])\+(.*)$/i.exec(re || '');
        if (!m) return re === '0' || /^(draw|jigo)$/i.test(re || '') ? 'Empate' : re;
        const side = m[1].toUpperCase() === 'B' ? 'Negras' : 'Blancas', how = m[2];
        if (/^r(esign)?$/i.test(how)) return `${side} por abandono`;
        if (/^t(ime)?$/i.test(how)) return `${side} por tiempo`;
        if (/^f(orfeit)?$/i.test(how)) return `${side} por incomparecencia`;
        return how ? `${side} por ${how}` : `${side} ganan`;
      };
      if (p.PB || p.BR) rows.push(['Negras', who(p.PB, p.BR)]);
      if (p.PW || p.WR) rows.push(['Blancas', who(p.PW, p.WR)]);
      if (p.RE) rows.push(['Resultado', res(p.RE)]);
      if (p.HA && p.HA !== '0') rows.push(['Handicap', p.HA]);
      if (p.KM) rows.push(['Komi', p.KM]);
      if (p.RU) rows.push(['Reglas', p.RU]);
      if (nMoves != null) rows.push(['Jugadas', String(nMoves)]);
      if (p.DT) rows.push(['Fecha', p.DT]);
      if (p.EV || p.RO) rows.push(['Evento', [p.EV, p.RO].filter(Boolean).join(' · ')]);
      if (p.GN) rows.push(['Partida', p.GN]);
      if (p.PC) rows.push(['Lugar', p.PC]);
      if (p.TM || p.OT) rows.push(['Tiempo', [p.TM && anTimeText(p.TM), p.OT].filter(Boolean).join(' + ')]);
      if (p.SO) rows.push(['Fuente', p.SO]);
      return rows;
    }
    // Texto del análisis (modelo 1: habla de la jugada que se ve en el tablero).
    // d: respuesta de /ai/analyze sobre la posición ANTERIOR a esa jugada (to_play = quien la hizo);
    // moveNo: nº de esa jugada (null = inicio, sin jugada todavía); persp: 'B' o 'W' para la ventaja;
    // mine: true si persp es el jugador (partidas contra la IA) -> "tu ventaja".
    function anAnalysisText(d, moveNo, persp, mine, thinkS) {
      const fmt = (v) => (v > 0 ? '+' : v < 0 ? '−' : '±') + Math.abs(Math.round(v * 10) / 10);
      const cs = d.candidates, best = cs[0], side = d.to_play === 'B' ? 'negras' : 'blancas';
      const lines = [];
      if (moveNo == null) lines.push(`Inicio · juegan ${side}`);
      else if (d.played) lines.push(`Jugada ${moveNo} (${side}): ${d.played.move} · ` +
        (d.played.loss <= 0.5 ? 'buena jugada' : `${fmt(-d.played.loss)} respecto a la mejor`) +
        (thinkS != null && Number.isFinite(+thinkS) ? ` · pensaste ${anThinkTxt(thinkS)}` : ''));   // PA5
      lines.push(`Mejor: ★ ${best.move}` + cs.slice(1).map((c, k) => ` · ${k + 2} ${c.move} (${fmt(c.scoreLead - best.scoreLead)})`).join(''));
      const adv = (d.to_play === persp ? 1 : -1) * best.scoreLead;
      const a = anAdvText(Math.round(adv * 10) / 10, persp, mine);
      lines.push(`${a.who} con la mejor: ${a.val}`);
      return lines.join('\n');
    }
    // ST1: resumen del estado del servidor para ⚙. s = respuesta de /server/status (null si no
    // respondió), ms = tiempo de respuesta. Devuelve {level: 'ok'|'warn'|'bad', warn: [...], lines: [[título, texto]]}.
    function srvStatusSummary(s, ms, nowIso) {
      if (!s) return { level: 'bad', warn: ['El servidor no responde'], lines: [] };
      const GB = (b) => b == null ? '?' : (b / 1073741824).toFixed(1) + ' GB';
      const MB = (b) => b == null ? '?' : (b / 1048576).toFixed(1) + ' MB';
      const up = (t) => t >= 86400 ? `${Math.floor(t / 86400)} d ${Math.floor(t % 86400 / 3600)} h` : t >= 3600 ? `${Math.floor(t / 3600)} h ${Math.floor(t % 3600 / 60)} min` : `${Math.floor(t / 60)} min`;
      const warn = [], ai = s.ai || {}, w = ai.worker || null;
      if (!ai.available) warn.push('KataGo no disponible' + (ai.engine_reason ? ` (${ai.engine_reason})` : ''));
      if (s.disk && s.disk.free / s.disk.total < 0.1) warn.push('Poco disco libre');
      if (s.mem && s.mem.available != null && s.mem.available / s.mem.total < 0.1) warn.push('Poca memoria libre');
      if (w && w.queue > 20) warn.push(`Cola de análisis larga (${w.queue})`);
      const errAt = w && w.last_error && Date.parse(w.last_error.at), now = Date.parse(nowIso || s.time);
      if (errAt && now - errAt < 86400000) warn.push('Error reciente en el análisis automático');
      const nGeneral = warn.length;   // TC: con la lista de tareas, los avisos de aquí abajo salen de ella
      // BK1: copias de seguridad (servidores anteriores no mandan el campo: sin línea ni aviso)
      const bk = s.backups, bkAt = bk && bk.last && Date.parse(bk.last);
      if (bk && !bkAt) warn.push('No hay copias de seguridad');
      else if (bk && now - bkAt > 2 * 86400000) warn.push('La última copia de seguridad tiene más de 2 días');
      // Archivo de partidas en el servidor: su pasada diaria y la última sincronización del PC (sin campo: sin línea)
      const ar = s.archivo, arP = ar && ar.pasada, arAt = arP && arP.fin && Date.parse(arP.fin), arPc = ar && ar.pc && ar.pc.at && Date.parse(ar.pc.at);
      if (ar && !arP) warn.push('El archivo no ha hecho todavía su pasada diaria');
      else if (arP && now - arAt > 2 * 86400000) warn.push('La pasada diaria del archivo no se ejecuta desde hace más de 2 días');
      else if (arP && !arP.ok) warn.push('Falló la pasada diaria del archivo' + (arP.fallos && arP.fallos.length ? ` (${arP.fallos.join(', ')})` : ''));
      if (ar && arP && (!arPc || now - arPc > 7 * 86400000)) warn.push('El PC no sincroniza el archivo desde hace más de 7 días (kifubara y copia local)');
      // FP6: bajada diaria de Fox (sin usuario o con un servidor anterior: sin línea ni aviso)
      const fx = s.fox, fxAt = fx && fx.last_ok_at && Date.parse(fx.last_ok_at);
      if (fx && fxAt && now - fxAt > 2 * 86400000) warn.push('Las partidas de Fox no se bajan desde hace más de 2 días');
      else if (fx && fx.last_error) warn.push(`Falló la última bajada de Fox (${fx.last_error})`);
      // VS5: biblioteca de vídeos (sin canales o con un servidor anterior: sin línea ni aviso)
      const vd = s.videos && s.videos.channels ? s.videos : null, vdAt = vd && vd.ok_at && Date.parse(vd.ok_at);
      if (vd && !vd.key) warn.push('Falta la clave de YouTube en el servidor (videos)');
      else if (vd && vd.errors.length) warn.push(`Vídeos: ${vd.errors.join('; ')}`);
      else if (vd && vdAt && now - vdAt > 2 * 86400000) warn.push('Los canales de vídeos no se revisan desde hace más de 2 días');
      const lines = [
        ['Conexión', `responde en ${ms} ms · ${s.server_version ? `servidor ${s.server_version} · ` : ''}BD v${s.schema_version} · en marcha ${up(s.uptime_s || 0)}`],
        ['KataGo', !ai.available ? `no disponible${ai.engine_reason ? ' · ' + ai.engine_reason : ''}`
          : `disponible · ${ai.engine_running ? 'cargado' : 'dormido'}` + (ai.move_ms_avg != null ? ` · jugada media ${(ai.move_ms_avg / 1000).toFixed(1)} s` : '')],
      ];
      if (w) {
        let t = w.enabled ? `activado · en cola ${w.queue}` : 'desactivado';
        if (w.current) t += ` · analizando ${w.current.label || 'partida'} (${w.current.done}/${w.current.total})`;
        if (w.enabled) t += ` · hoy ${w.done_today}`;
        if (w.last_error) t += ` · último error: ${w.last_error.msg} (${w.last_error.at.slice(0, 16).replace('T', ' ')})`;
        lines.push(['Análisis', t]);
      }
      lines.push(['Máquina', [s.disk && `disco ${GB(s.disk.free)} libres de ${GB(s.disk.total)}`,
        s.mem && s.mem.available != null && `memoria ${GB(s.mem.available)} libres de ${GB(s.mem.total)}`,
        s.load && `carga ${s.load.join(' ')}${s.cpus ? ` (${s.cpus} CPU)` : ''}`,
        s.cache && s.cache.rows != null && `caché ${s.cache.rows} posiciones (${MB(s.cache.bytes)})`].filter(Boolean).join(' · ')]);
      if (ar) {
        const days = (t) => { const h = Math.floor((now - t) / 3600000); return h < 1 ? 'hace un momento' : h < 24 ? `hace ${h} h` : `hace ${Math.floor(h / 24)} d`; };
        const g = arP && arP.gte || {}, pgo = arP && arP.playgo || {};
        lines.push(['Archivo', !arP ? 'sin pasada diaria todavía'
          : [`última pasada ${arP.fin.slice(0, 16).replace('T', ' ')}${arP.ok ? '' : ' · FALLÓ' + (arP.fallos && arP.fallos.length ? ' ' + arP.fallos.join(', ') : '')}`,
             g.bajadas_hoy != null && `GtE: ${g.bajadas_hoy} bajadas hoy, ${g.pendientes} pendientes`,
             pgo.pendientes != null && (pgo.permitido ? `PlayGo: ${pgo.bajadas_hoy} bajadas hoy, ${pgo.pendientes} pendientes`
               : `PlayGo: ${pgo.pendientes} pendientes (sin permiso aún)`),
             `PC: ${arPc ? days(arPc) + (ar.pc.kifubara_hoy != null ? ` (kifubara ${ar.pc.kifubara_hoy})` : '') : 'nunca'}`].filter(Boolean).join(' · ')]);
      }
      if (s.pc && s.pc.total) lines.push(['Análisis del PC', `${s.pc.done} de ${s.pc.total} partidas` + (s.pc.last_at ? ` · última ${s.pc.last_at.slice(0, 16).replace('T', ' ')} UTC` : '')]);   // PC2
      if (fx) lines.push(['Fox', `${fxAt ? `última bajada ${fx.last_ok_at.slice(0, 16).replace('T', ' ')} UTC` : 'sin bajadas todavía'} · ${fx.games} partidas`]);
      if (vd) lines.push(['Vídeos', [vdAt ? `última revisión ${vd.ok_at.slice(0, 16).replace('T', ' ')} UTC` : 'sin revisar todavía', `${vd.library} en la biblioteca`,
        `${vd.copies} copias (${GB(vd.copies_bytes)})`, vd.pending && `${vd.pending} por copiar`, vd.copy_at && `PC: ${vd.copy_at.slice(0, 16).replace('T', ' ')} UTC`].filter(Boolean).join(' · ')]);
      if (bk) lines.push(['Backups', bkAt ? `último ${bk.last.slice(0, 16).replace('T', ' ')} UTC · ${bk.count} copias` : 'ninguno']);
      if (!Array.isArray(s.tareas)) return { level: warn.length ? 'warn' : 'ok', warn, lines };   // servidor anterior
      // TC: una línea por tarea automática; los datos que tenían línea propia pasan a su detalle
      warn.length = nGeneral;
      const info = {}, own = { Backups: 'backup', Archivo: 'archivo', 'Análisis del PC': 'analisis', Fox: 'fox', 'Vídeos': 'canales' };
      for (const [k, v] of lines) if (own[k]) info[own[k]] = v;
      const tasks = s.tareas.map(t => tkRow(t, now, info[t.id]));
      for (const t of tasks) if (t.alert) warn.push(`${t.name}: ${t.summary}`);
      return { level: warn.length ? 'warn' : 'ok', warn, lines: lines.filter(l => !own[l[0]]), tasks };
    }
    // TC: una tarea de /server/status → lo que se pinta. now en ms.
    const TK_ICON = { ok: '🟢', warn: '🟡', bad: '🔴', never: '⚪' };
    function tkWhen(at, now) {
      const t = at ? new Date(at) : null;
      if (!t || isNaN(t)) return '';
      const p = (n) => String(n).padStart(2, '0'), hm = `${p(t.getHours())}:${p(t.getMinutes())}`, n = new Date(now);
      const day = (d) => Math.round((new Date(n.getFullYear(), n.getMonth(), n.getDate()) - new Date(d.getFullYear(), d.getMonth(), d.getDate())) / 86400000);
      return day(t) <= 0 ? `hoy ${hm}` : day(t) === 1 ? `ayer ${hm}` : `${p(t.getDate())}/${p(t.getMonth() + 1)} ${hm}`;
    }
    function tkRow(t, now, info) {
      const text = [t.where === 'pc' ? t.pc : '', t.running ? 'en marcha' : tkWhen(t.at, now), t.summary].filter(Boolean).join(' · ');
      return { id: t.id, name: t.name, icon: TK_ICON[t.state] || '⚪', text, summary: t.summary || 'mira el detalle', alert: !!t.alert, detail: [t.detail, info].filter(Boolean).join('\n'), pc: t.where === 'pc' };
    }
    // RL1: reloj de entrenamiento (solo del jugador; WORKPLAN_IA.md, sección RL). Tiempos en ms.
    // Sistema: {type:'none'} | {type:'byoyomi', main (s), periods, period (s)}
    //        | {type:'canadian', main (s), stones, block (s)}: tras el principal, bloques de `stones`
    //          piedras en `block` s; el bloque sigue corriendo de un turno a otro y se renueva lleno
    //          al jugar su última piedra.
    // Estado entre turnos: byoyomi {mainMs, periods, overMs, expired}; canadiense {mainMs, stones,
    // blockMs, overMs, expired}. Dentro del turno todo se deriva de e = ms pensados en este turno.
    const TC_LIMITS = { main: [0, 10800], periods: [1, 30], period: [1, 600], stones: [1, 50], block: [60, 3600] };
    function tcNormalize(c) {
      if (!c || (c.type !== 'byoyomi' && c.type !== 'canadian')) return { type: 'none' };
      const cl = (v, [lo, hi], def) => { const n = v == null || v === '' ? NaN : Math.round(Number(v)); return Number.isFinite(n) ? Math.max(lo, Math.min(hi, n)) : def; };
      if (c.type === 'canadian') return { type: 'canadian', main: cl(c.main, TC_LIMITS.main, 0), stones: cl(c.stones, TC_LIMITS.stones, 25), block: cl(c.block, TC_LIMITS.block, 600) };
      return { type: 'byoyomi', main: cl(c.main, TC_LIMITS.main, 0), periods: cl(c.periods, TC_LIMITS.periods, 5), period: cl(c.period, TC_LIMITS.period, 30) };
    }
    function tcStart(sys) {
      if (sys && sys.type === 'canadian') return { mainMs: sys.main * 1000, stones: sys.stones, blockMs: sys.block * 1000, overMs: 0, expired: false };
      return sys && sys.type === 'byoyomi' ? { mainMs: sys.main * 1000, periods: sys.periods, overMs: 0, expired: false } : null;
    }
    // Reloj tras pensar e ms en el turno que empezó en st. phase: 'main' | 'byo' | 'can' | 'over'.
    // En byoyomi un periodo se consume entero solo si se agota; al pulsar, el siguiente vuelve lleno.
    // En canadiense: stones = piedras que faltan del bloque, blockMs = lo que queda del bloque;
    // block / blockFull = tamaño del bloque (para la renovación al pulsar y el SGF).
    function tcAt(sys, st, e) {
      if (sys.type === 'canadian') {
        const N = sys.stones, F = sys.block * 1000, base = { block: N, blockFull: F };
        if (st.expired) return Object.assign({ phase: 'over', mainMs: 0, stones: 0, blockMs: 0, overMs: st.overMs + e }, base);
        if (e < st.mainMs) return Object.assign({ phase: 'main', mainMs: st.mainMs - e, stones: st.stones, blockMs: st.blockMs, overMs: 0 }, base);
        const rest = e - st.mainMs;
        if (rest < st.blockMs) return Object.assign({ phase: 'can', mainMs: 0, stones: st.stones, blockMs: st.blockMs - rest, overMs: 0 }, base);
        return Object.assign({ phase: 'over', mainMs: 0, stones: st.stones, blockMs: 0, overMs: rest - st.blockMs }, base);
      }
      const P = sys.period * 1000;
      if (st.expired) return { phase: 'over', mainMs: 0, periods: 0, periodMs: 0, overMs: st.overMs + e };
      if (e < st.mainMs) return { phase: 'main', mainMs: st.mainMs - e, periods: st.periods, periodMs: P, overMs: 0 };
      const rest = e - st.mainMs, used = Math.floor(rest / P);
      if (used < st.periods) return { phase: 'byo', mainMs: 0, periods: st.periods - used, periodMs: P - rest % P, overMs: 0 };
      return { phase: 'over', mainMs: 0, periods: 0, periodMs: 0, overMs: rest - st.periods * P };
    }
    // Estado para el turno siguiente al pulsar el reloj tras e ms. Pasado el último periodo, el
    // reloj se queda en negativo y sigue acumulando (solo aviso: la partida no termina).
    function tcPress(sys, st, e) {
      const a = tcAt(sys, st, e);
      if (sys.type === 'canadian') {   // una piedra menos; con la última, bloque nuevo lleno
        if (a.phase === 'over') return { mainMs: 0, stones: 0, blockMs: 0, overMs: a.overMs, expired: true };
        if (a.phase === 'main') return { mainMs: a.mainMs, stones: st.stones, blockMs: st.blockMs, overMs: 0, expired: false };
        return a.stones > 1 ? { mainMs: 0, stones: a.stones - 1, blockMs: a.blockMs, overMs: 0, expired: false }
          : { mainMs: 0, stones: a.block, blockMs: a.blockFull, overMs: 0, expired: false };
      }
      if (a.phase === 'over') return { mainMs: 0, periods: 0, overMs: a.overMs, expired: true };
      return { mainMs: a.mainMs, periods: a.periods, overMs: 0, expired: false };
    }
    // Avisos del turno (instantes desde el inicio del turno): entrada en byoyomi, cuenta atrás de
    // cada periodo (desde min(9, periodo-1) hasta 1), periodo consumido (left = los que quedan)
    // y fin del último periodo. tcEvents devuelve los de (e0, e1], en orden.
    // Canadiense: entrada en el bloque, "quedan N piedras" al empezar el turno si quedan 5 o menos
    // (ya dentro del bloque), cuenta atrás de los últimos segundos del bloque y fin del bloque.
    function tcEventTimes(sys, st) {
      if (sys && sys.type === 'canadian' && !st.expired) {
        const out = [], end = st.mainMs + st.blockMs;
        if (st.mainMs > 0) out.push({ t: st.mainMs, kind: 'can_start', stones: st.stones });
        else if (st.stones <= 5) out.push({ t: 1, kind: 'stones_left', n: st.stones });
        for (let n = Math.min(9, Math.ceil(st.blockMs / 1000) - 1); n >= 1; n--) out.push({ t: end - n * 1000, kind: 'count', n });
        out.push({ t: end, kind: 'timeout' });
        return out;
      }
      if (!sys || sys.type !== 'byoyomi' || st.expired) return [];
      const P = sys.period * 1000, out = [], t0 = st.mainMs;
      if (t0 > 0) out.push({ t: t0, kind: 'byo_start', periods: st.periods });
      for (let k = 0; k < st.periods; k++) {
        const ts = t0 + k * P, left = st.periods - k;
        for (let n = Math.min(9, sys.period - 1); n >= 1; n--) out.push({ t: ts + P - n * 1000, kind: 'count', n });
        out.push(left > 1 ? { t: ts + P, kind: 'period_used', left: left - 1 } : { t: ts + P, kind: 'timeout' });
      }
      return out;
    }
    function tcEvents(sys, st, e0, e1) { return tcEventTimes(sys, st).filter(ev => ev.t > e0 && ev.t <= e1); }
    function tcFmt(ms, up) {
      const s = up ? Math.floor(ms / 1000) : Math.ceil(ms / 1000), h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60, ss = String(s % 60).padStart(2, '0');
      return h ? `${h}:${String(m).padStart(2, '0')}:${ss}` : `${m}:${ss}`;
    }
    function tcLabel(a) {
      if (a.phase === 'main') return tcFmt(a.mainMs);
      if (a.phase === 'can') return `${tcFmt(a.blockMs)} (${a.stones})`;   // como IGS: tiempo del bloque (piedras que faltan)
      if (a.phase === 'byo') return `${a.periods} × ${tcFmt(a.periodMs)}`;
      return '−' + tcFmt(a.overMs, true);
    }
    function tcSgfOT(sys) { return sys.type === 'canadian' ? `${sys.stones}/${sys.block} Canadian` : `${sys.periods}x${sys.period} byo-yomi`; }
    // Propiedades SGF de una jugada mía: TT = segundos pensados (propiedad propia de TsumeVault,
    // se mide también sin reloj); TS[1] = me salté el tiempo mínimo de reflexión (propia también);
    // con reloj, BL/WL = tiempo restante (del periodo en byoyomi) y OB/OW = periodos restantes;
    // en canadiense, BL/WL y OB/OW = tiempo y piedras del bloque tras pulsar (bloque nuevo lleno si
    // era la última); OB[0] = me pasé del último periodo o del bloque.
    function tcMoveProps(color, rec) {
      const s1 = (ms) => String(Math.round(ms / 100) / 10);
      let s = `TT[${s1(rec.t)}]` + (rec.s ? 'TS[1]' : '');
      const a = rec.a;
      if (a) {
        if (a.phase === 'main') s += `${color}L[${s1(a.mainMs)}]`;
        else if (a.phase === 'byo') s += `${color}L[${s1(a.periodMs)}]O${color}[${a.periods}]`;
        else if (a.phase === 'can') s += a.stones > 1 ? `${color}L[${s1(a.blockMs)}]O${color}[${a.stones - 1}]` : `${color}L[${s1(a.blockFull)}]O${color}[${a.block}]`;
        else s += `${color}L[0]O${color}[0]`;
      }
      return s;
    }
    // Resumen de tiempos de una partida guardada (histórico): media pensada por jugada mía, jugada
    // en la que entré en byoyomi y en la que se me acabó el tiempo (null si no hay datos), y cuántas
    // veces me salté el tiempo mínimo de reflexión (TS[1]).
    function tcSgfSummary(sgf, myColor) {
      const re = /;([BW])\[([a-s]{0,2})\]((?:[A-Z]+\[[^\]]*\])*)/g;
      let m, n = 0, sum = 0, cnt = 0, byoMove = null, timeoutMove = null, hasClock = false, skips = 0;
      while ((m = re.exec(String(sgf || '')))) {
        n++;
        if (m[1] !== myColor) continue;
        const prop = (k) => { const r = new RegExp('(?:^|\\])' + k + '\\[([^\\]]*)\\]').exec(m[3]); return r ? r[1] : null; };
        const tt = prop('TT'), ob = prop('O' + myColor);
        if (tt != null && Number.isFinite(parseFloat(tt))) { sum += parseFloat(tt); cnt++; }
        if (prop('TS') === '1') skips++;
        if (prop(myColor + 'L') != null) hasClock = true;
        if (ob != null && byoMove == null) byoMove = n;
        if (ob === '0' && timeoutMove == null) timeoutMove = n;
      }
      const ot = /\bOT\[([^\]]*)\]/.exec(String(sgf || '')), tm = /\bTM\[([\d.]+)\]/.exec(String(sgf || ''));
      return { avgMs: cnt ? Math.round(sum / cnt * 1000) : null, timed: cnt, byoMove, timeoutMove, clock: hasClock, ot: ot ? ot[1] : null, tm: tm ? parseFloat(tm[1]) : null, skips };
    }
    // RL4: texto de los tiempos a partir de tcSgfSummary: corto para la fila de Play y largo para su título;
    // more = lo del largo sin la media (el desplegable del histórico la pone aparte).
    // null si la partida no tiene tiempos (anteriores al reloj).
    function tcHistoryText(sm) {
      if (!sm || sm.avgMs == null) return null;
      const sec = sm.avgMs / 1000, avg = sec < 60 ? `${sec < 10 ? sec.toFixed(1) : Math.round(sec)} s` : tcFmt(sm.avgMs);
      let short = `⏱ ${avg}/jug`; const more = [];
      if (sm.ot) {
        const m = /^(\d+)x(\d+) byo-yomi$/.exec(sm.ot), c = /^(\d+)\/(\d+) Canadian$/.exec(sm.ot), main = sm.tm || 0;
        const dur = (s) => s % 60 ? `${s} s` : `${s / 60} min`;
        more.push(`reloj ${m ? `${dur(main)} + ${m[1]} × ${m[2]} s` : c ? `${dur(main)} + ${c[1]} piedras / ${dur(+c[2])}` : sm.ot}`);
      }
      if (sm.byoMove != null) { short += ` · byo ${sm.byoMove}`; more.push(`entraste en byoyomi en la jugada ${sm.byoMove}`); }
      if (sm.timeoutMove != null) { short += ` · ⏰ ${sm.timeoutMove}`; more.push(`se te acabó el tiempo en la jugada ${sm.timeoutMove}`); }
      if (sm.skips) { short += ` · ⏭ ${sm.skips}`; more.push(`te saltaste la espera ${sm.skips} ${sm.skips === 1 ? 'vez' : 'veces'}`); }
      return { short, long: [`Media pensada por jugada: ${avg} (${sm.timed} jugadas)`, ...more].join(' · '), more };
    }
    // RL3: qué decir y cómo vibrar en cada aviso del reloj. key = nombre de la grabación propia
    // (audio/clock/<key>.mp3); si no existe, se dice text con la voz del navegador.
    // spoken: últimos segundos de la cuenta atrás que se dicen en voz (0–9; sin valor, 9). Los demás
    // números solo vibran (quiet).
    function tcEventCue(ev, spoken = 9) {
      const W = ['cero', 'uno', 'dos', 'tres', 'cuatro', 'cinco', 'seis', 'siete', 'ocho', 'nueve'];
      switch (ev.kind) {
        case 'byo_start': return ev.periods === 1 ? { key: 'ultimo_periodo', text: 'Byoyomi. Último periodo', vib: [300, 100, 300] }
          : { key: 'byoyomi', text: 'Byoyomi', vib: [300] };
        case 'count': return Object.assign({ key: String(ev.n), text: W[ev.n] || String(ev.n), vib: [60] }, ev.n > spoken ? { quiet: true } : {});
        case 'period_used': return ev.left === 1 ? { key: 'ultimo_periodo', text: 'Último periodo', vib: [300, 100, 300] }
          : { key: 'quedan_' + ev.left, text: 'Quedan ' + ev.left, vib: [400] };
        case 'can_start': return { key: 'canadiense', text: 'Byoyomi canadiense', vib: [300] };
        case 'stones_left': return ev.n === 1 ? { key: 'piedras_1', text: 'Queda una piedra', vib: [300, 100, 300] }
          : { key: 'piedras_' + ev.n, text: `Quedan ${ev.n} piedras`, vib: [400] };
        case 'timeout': return { key: 'fuera_de_tiempo', text: 'Fuera de tiempo', vib: [500, 150, 500, 150, 500] };
        default: return null;
      }
    }
    // Grabaciones que puede usar una partida con este sistema (para precargarlas).
    function tcCueKeys(sys, spoken = 9) {
      if (sys && sys.type === 'canadian') {
        const k = ['canadiense', 'fuera_de_tiempo'];
        for (let n = 1; n <= Math.min(spoken, sys.block - 1); n++) k.push(String(n));
        for (let n = 1; n <= Math.min(5, sys.stones); n++) k.push('piedras_' + n);
        return k;
      }
      if (!sys || sys.type !== 'byoyomi') return [];
      const k = ['byoyomi', 'ultimo_periodo', 'fuera_de_tiempo'];
      for (let n = 1; n <= Math.min(spoken, sys.period - 1); n++) k.push(String(n));
      for (let n = 2; n < sys.periods; n++) k.push('quedan_' + n);
      return k;
    }
    // PA2: partida pedida desde una casilla de la rejilla (i = índice de rango, h = handicap con
    // signo: + recibo, − doy). En igualadas, el color contrario al de la última igualada no borrada
    // contra ese nivel (por played_at); si no hay ninguna, negras. Con handicap el color lo fija aiNewGame.
    function aiCellGameParams(games, level, h) {
      if (h !== 0) return { level, hc: Math.abs(h), holder: h > 0 ? 'me' : 'ai', color: 'B' };
      let last = null;
      for (const g of games || []) {
        if (g.deleted || g.ai_level !== level || g.handicap !== 0) continue;
        if (!last || String(g.played_at) > String(last.played_at)) last = g;
      }
      return { level, hc: 0, holder: 'me', color: last ? (last.my_color === 'B' ? 'W' : 'B') : 'B' };
    }
    // PA3: ms que faltan para poder jugar con un mínimo de minS segundos pensados (0 = ya se puede).
    // skipped: la espera de este turno se saltó con doble toque (jugada obvia).
    function aiThinkLeft(minS, spentMs, skipped) {
      if (skipped) return 0;
      const m = Math.max(0, Math.round(+minS || 0)) * 1000;
      return Math.max(0, Math.ceil(m - (+spentMs || 0)));
    }
    // Saltos de la espera que quedan en la partida (max null/undefined = sin límite -> null).
    function aiSkipsLeft(max, used) { return max == null ? null : Math.max(0, max - (used || 0)); }
    // Ajuste guardado del límite: nunca tocado = 10, vacío = sin límite (null), 0 = ninguno.
    function aiMaxSkipsOf(raw) {
      if (raw == null) return 10;
      return /^\d{1,3}$/.test(raw) ? +raw : null;
    }
    // PA5: segundos pensados (TT) por jugada de la línea principal; out[i] = jugada i (1..n), null sin dato.
    function anMoveTimes(sgf) {
      const re = /;([BW])\[([a-s]{0,2})\]((?:[A-Z]+\[[^\]]*\])*)/g, out = [null];
      let m;
      while ((m = re.exec(String(sgf || '')))) {
        const r = /(?:^|\])TT\[([^\]]*)\]/.exec(m[3]), v = r ? parseFloat(r[1]) : NaN;
        out.push(Number.isFinite(v) ? v : null);
      }
      return out;
    }
    function anThinkTxt(s) {
      if (s == null || !Number.isFinite(+s)) return '';
      s = +s;
      if (s >= 60) { const t = Math.round(s); return `${Math.floor(t / 60)}:${String(t % 60).padStart(2, '0')}`; }
      return (s < 10 ? String(Math.round(s * 10) / 10) : String(Math.round(s))) + ' s';
    }
    // PA4: texto de la estimación del visor (score_white con signo: + ganan blancas).
    function anEstText(scoreWhite, persp, mine) {
      const a = anAdvText(Math.round((persp === 'B' ? -1 : 1) * scoreWhite * 10) / 10, persp, mine);
      return `Estimación: ${a.who.toLowerCase()} ${a.val}`;
    }
    // PA6: estado del análisis automático de una partida (respuesta de /ai/analysis_status).
    // icon para el histórico; text para junto al 📈 del visor; title al pasar el ratón.
    function anStatusText(s) {
      const st = s && s.state;
      if (st === 'done' && s.pc) return { icon: '✓✓', text: '✓✓', title: 'Analizada a fondo en el PC' };   // PC2
      if (st === 'done') return { icon: '✓', text: '✓', title: 'Analizada: gráfica y errores listos' };
      if (st === 'queued') return { icon: '⏳', text: '⏳ en cola', title: 'En la cola de análisis del servidor' };
      if (st === 'running') {
        const what = s.phase === 'errores' ? 'errores' : 'gráfica';
        const prog = Number.isFinite(s.done) && Number.isFinite(s.total) ? ` ${s.done}/${s.total}` : '';
        return { icon: '⏳', text: `⏳ ${what}${prog}`, title: `Analizándose en el servidor: ${what}${prog}` };
      }
      return { icon: '', text: '', title: '' };
    }
    // FX1: estado de Fox (respuesta de /fox/status) → lo que pinta la línea de las estadísticas de Play.
    // cells: la ventana del rango actual, de la más antigua a la más reciente: 'w' victoria, 'l' derrota,
    // 'p' hueco aún por jugar. up/down: victorias/derrotas seguidas para subir/bajar uno ('✓' = ya
    // conseguida; si la doble aún es posible, Fox espera a ver si llega; '' = no existe). tip: tooltip.
    function foxSummary(st) {
      if (!st || !st.rank) return null;
      const seq = String(st.seq || '');
      const cells = [...seq].map(c => c === '+' ? 'w' : 'l');
      if (st.window) while (cells.length < st.window) cells.push('p');
      const n = st.need || {}, nx = st.next || {};
      const arrow = (v) => v == null ? '' : v === 0 ? '✓' : String(v);
      const tip = [`${st.nick || st.uid} · Fox ${st.rank} · ${st.won}-${st.lost} en total`];
      if (st.window) {
        tip.push(`Partidas de rango como ${st.rank}: ${st.games_at_rank} (cuentan las últimas ${st.window})`);
        const line = (key, what, dbl) => {
          if (!nx[key] || !st.rules || st.rules[key] == null) return;
          const v = n[key];
          tip.push(v == null ? `${nx[key]}: ya no es posible` + (dbl ? ` (solo dentro de las ${st.window} primeras)` : '')
            : v === 0 ? `${nx[key]}: conseguida` + (!dbl && n[key.replace('1', '2')] > 0 ? ' (Fox espera: aún puedes llegar a la doble)' : '')
              : `${nx[key]}: ${v} ${what} seguidas` + (dbl ? ` (dentro de las ${st.window} primeras)` : ''));
        };
        line('up1', 'victorias', false); line('up2', 'victorias', true);
        line('down1', 'derrotas', false); line('down2', 'derrotas', true);
      } else if (seq) tip.push(`Últimas partidas de rango: ${seq.length}`);
      return { rank: st.rank, cells, up: arrow(n.up1), down: arrow(n.down1), tip };
    }
    // ── fin IA3 funciones puras ──

    const AI_GAME_KEY = 'ai_current_game', AI_FORM_KEY = 'ai_form', AI_DELAY_KEY = 'ai_min_delay_ms';
    const AI_THINK_KEY = 'ai_min_think_s';   // PA3: segundos mínimos pensados antes de poder jugar (0 = sin mínimo)
    const AI_SKIPS_KEY = 'ai_max_skips';   // saltos de esa espera permitidos por partida (vacío = sin límite); cada partida guarda el suyo
    const AI_SPOKEN_KEY = 'ai_spoken_count_s';   // últimos segundos de la cuenta atrás dichos en voz (0–9, por defecto 9)
    let aiActive = false;     // pestaña Play activa (análogo a gmActive/jsActive)
    let aiGame = null;        // partida en curso o la última terminada (localStorage)
    let aiBusy = false;       // esperando al servidor (jugada o recuento)
    let aiStatusInfo = null;  // respuesta de /ai/status
    // Etiquetas de los motores extra: las últimas que publicó el servidor, guardadas para verlas sin conexión
    const AI_LABELS_KEY = 'ai_level_labels';
    let aiLabels = (() => { try { const o = JSON.parse(lsGet(AI_LABELS_KEY) || '{}'); return o && typeof o === 'object' ? o : {}; } catch (e) { return {}; } })();
    function aiLevelLabel(level) { return aiLevelName(level, aiLabels); }
    const AI_STRENGTHS_KEY = 'ai_level_strengths';
    let aiStrengths = (() => { try { const o = JSON.parse(lsGet(AI_STRENGTHS_KEY) || '{}'); return o && typeof o === 'object' ? o : {}; } catch (e) { return {}; } })();
    let aiPendingTap = null;  // doble toque (tapConfirm)
    let aiError = '';         // último error de red, se muestra con el botón Reintentar
    let aiBusyTok = null;     // dueño de aiBusy: una petición solo libera el ocupado que ella tomó
    let aiEst = null;         // estimación visible: {n: nº de jugadas cuando se pidió, score, ownership}
    let aiEstimating = false;
    function aiSetBusy() { const t = {}; aiBusyTok = t; aiBusy = true; return t; }
    function aiClearBusy(t) { if (aiBusyTok === t) { aiBusyTok = null; aiBusy = false; } }

    // ── RL2: reloj de entrenamiento (lógica en tc*, funciones puras) ──
    // En la partida (localStorage): tc (sistema o null), clk (estado al empezar mi turno), tlog[i]
    // (lo pensado en mi jugada i), turnSpent (ms pensados en el turno sin contar el tramo en marcha),
    // paused y pending (jugada puesta y aún sin pulsar el reloj; no está en moves, así que no se
    // envía al servidor). El tiempo se mide siempre; con reloj, además, se pulsa a mano.
    const AI_CLOCK_KEY = 'ai_clock';
    const aiClk = { segStart: null, lastE: 0, timer: null, lastSave: 0 };
    function aiClockOn(g) { return !!(g && g.tc && (g.tc.type === 'byoyomi' || g.tc.type === 'canadian') && g.clk); }
    function aiClockPrefs() { try { return tcNormalize(JSON.parse(lsGet(AI_CLOCK_KEY) || 'null')); } catch (e) { return { type: 'none' }; } }
    function aiTurnE(g) { return (g.turnSpent || 0) + (aiClk.segStart != null ? performance.now() - aiClk.segStart : 0); }
    function aiEstShown(g) { return !!(aiEst && aiEst.n === g.moves.length); }
    function aiClockShouldRun(g) {
      return !!g && aiActive && g.status === 'playing' && !aiBusy && aiToPlay(g) === g.my_color
        && !g.paused && !aiEstShown(g) && document.visibilityState === 'visible';
    }
    // Arranca o para el tramo en marcha según el estado; se llama tras cada cambio (aiRenderStatus).
    function aiClockSync() {
      const g = aiGame, run = aiClockShouldRun(g);
      if (run && aiClk.segStart == null) {
        aiClk.segStart = performance.now(); aiClk.lastE = g.turnSpent || 0; aiClk.lastSave = aiClk.segStart;
        if (!aiClk.timer) aiClk.timer = setInterval(aiClockTick, 200);
      } else if (!run && aiClk.segStart != null) {
        if (g) { g.turnSpent = aiTurnE(g); aiSave(); }
        aiClk.segStart = null;
      }
      if (!run && aiClk.timer) { clearInterval(aiClk.timer); aiClk.timer = null; }
      aiWakeSync();   // RL3
    }
    function aiClockTick() {
      const g = aiGame;
      if (!aiClockShouldRun(g) || aiClk.segStart == null) { aiClockSync(); return; }
      const e = aiTurnE(g);
      if (aiClockOn(g)) for (const ev of tcEvents(g.tc, g.clk, aiClk.lastE, e)) if (e - ev.t < 1500) aiClockEvent(ev);   // si la app estuvo congelada, no se recitan los atrasados
      aiClk.lastE = e;
      const now = performance.now();
      if (now - aiClk.lastSave > 5000) { g.turnSpent = e; aiClk.segStart = now; aiClk.lastSave = now; aiSave(); }   // por si se cierra la app de golpe
      const lk = aiThinkMs(g) > 0;   // PA3: cuenta atrás del mínimo y, al llegar a 0, Pasar vuelve a estar disponible
      if (lk || aiClk.thinkLock) {
        const was = aiClk.thinkLock; aiClk.thinkLock = lk; aiRenderStatus();
        if (was && !lk) { aiFlashGo(g); aiGoCue(); }   // PB1: destello (y vibración y tic) al poder jugar
      }
      else if (aiClockOn(g)) aiRenderHint();
    }
    // ── RL3: avisos (voz del navegador o grabaciones propias, y vibración) ──
    // Grabaciones: audio/clock/<key>.mp3 (byoyomi, 1…9, quedan_2…, ultimo_periodo, fuera_de_tiempo).
    // Se comprueba primero byoyomi.mp3: si no está, todo va con voz sin pedir más ficheros. Las que
    // falten de un juego incompleto también se dicen con voz. El silencio general de ⚙ las calla;
    // la vibración va siempre.
    const aiVoice = { probe: null, audio: {}, ok: {}, primed: false, voice: null };
    function aiClockPreload(g) {
      if (!aiClockOn(g) || aiVoice.probe === 'missing') return;
      const load = (key, onDone) => {
        if (aiVoice.audio[key]) { if (onDone) onDone(aiVoice.ok[key]); return; }
        const a = new Audio(`audio/clock/${key}.mp3`); a.preload = 'auto';
        aiVoice.audio[key] = a;
        a.addEventListener('canplaythrough', () => { aiVoice.ok[key] = true; if (onDone) onDone(true); onDone = null; }, { once: true });
        a.addEventListener('error', () => { aiVoice.ok[key] = false; if (onDone) onDone(false); onDone = null; }, { once: true });
        a.load();
      };
      const rest = () => tcCueKeys(g.tc, aiSpokenCountS()).forEach(k => load(k));
      if (aiVoice.probe === 'ok') { rest(); return; }
      if (aiVoice.probe === 'loading') return;
      aiVoice.probe = 'loading';
      load('byoyomi', (ok) => { aiVoice.probe = ok ? 'ok' : 'missing'; if (ok && aiClockOn(aiGame)) tcCueKeys(aiGame.tc, aiSpokenCountS()).forEach(k => load(k)); });
    }
    function aiSpeak(text) {
      const ss = window.speechSynthesis; if (!ss || typeof SpeechSynthesisUtterance === 'undefined') return;
      try {
        if (!aiVoice.voice) { const vs = ss.getVoices() || []; aiVoice.voice = vs.find(v => v.lang === 'es-ES') || vs.find(v => /^es/i.test(v.lang)) || null; }
        ss.cancel();   // la cuenta atrás no se acumula: cada número sustituye al anterior
        const u = new SpeechSynthesisUtterance(text);
        u.lang = 'es-ES'; if (aiVoice.voice) u.voice = aiVoice.voice;
        u.rate = 1.15; u.volume = sfxVolume / 100;
        ss.speak(u);
      } catch (e) { }
    }
    // Algunos móviles solo dejan hablar después de un toque: se "despierta" la voz en uno.
    function aiSpeechPrime() {
      if (aiVoice.primed || !window.speechSynthesis || typeof SpeechSynthesisUtterance === 'undefined') return;
      aiVoice.primed = true;
      try { const u = new SpeechSynthesisUtterance(' '); u.lang = 'es-ES'; u.volume = 0; window.speechSynthesis.speak(u); } catch (e) { }
    }
    function aiClockEvent(ev) {
      const cue = tcEventCue(ev, aiSpokenCountS()); if (!cue) return;
      try { if (navigator.vibrate) navigator.vibrate(cue.vib); } catch (e) { }
      if (!soundEnabled || cue.quiet) return;
      const a = aiVoice.ok[cue.key] ? aiVoice.audio[cue.key] : null;
      if (a) {
        try { if (window.speechSynthesis) window.speechSynthesis.cancel(); a.currentTime = 0; a.volume = sfxVolume / 100; a.play().catch(() => aiSpeak(cue.text)); }
        catch (e) { aiSpeak(cue.text); }
      } else aiSpeak(cue.text);
    }
    // Pantalla encendida mientras haya una partida con reloj en marcha (si se apagara, se pausaría).
    let aiWake = null, aiWakeReq = false;
    function aiWakeSync() {
      const g = aiGame, want = aiClockOn(g) && aiActive && g.status === 'playing' && !g.paused && document.visibilityState === 'visible';
      if (want && !aiWake && !aiWakeReq && navigator.wakeLock) {
        aiWakeReq = true;
        navigator.wakeLock.request('screen').then(l => {
          aiWakeReq = false; aiWake = l; l.addEventListener('release', () => { if (aiWake === l) aiWake = null; });
          if (!(aiClockOn(aiGame) && aiActive && aiGame.status === 'playing' && !aiGame.paused)) aiWakeSync();
        }).catch(() => { aiWakeReq = false; });
      } else if (!want && aiWake) { const l = aiWake; aiWake = null; l.release().catch(() => { }); }
    }
    // Empieza mi turno (aparece la jugada de la IA, o empiezo yo): el contador vuelve a 0.
    function aiTurnStart(g) { g.turnSpent = 0; g.pending = null; g.thinkSkip = false; aiClk.segStart = null; aiClk.lastE = 0; }
    // Jugada confirmada (con reloj, al pulsarlo): registra lo pensado y el reloj del turno siguiente.
    function aiCommit(vertex) {
      const g = aiGame, e = Math.round(aiTurnE(g));
      aiClk.segStart = null;
      if (!aiIsHumanLevel(g.level)) {   // contra humano no se registran tiempos
        if (!Array.isArray(g.tlog)) g.tlog = [];
        const on = aiClockOn(g);
        g.tlog[g.moves.length] = Object.assign({ t: e, a: on ? tcAt(g.tc, g.clk, e) : null }, g.thinkSkip ? { s: 1 } : {});
        if (on) g.clk = tcPress(g.tc, g.clk, e);
      }
      g.turnSpent = 0; g.pending = null; g.thinkSkip = false;
      aiPlayMine(vertex);
    }
    function aiPress() {
      const g = aiGame;
      aiSpeechPrime();   // RL3
      if (!aiActive || !aiClockOn(g) || !aiIsMyTurn() || g.paused || !g.pending) return;
      aiCommit(g.pending);
    }
    function aiTogglePause() {
      const g = aiGame;
      if (!aiActive || !aiClockOn(g) || g.status !== 'playing') return;
      g.paused = !g.paused;
      aiSpeechPrime();
      aiClockSync(); aiSave(); aiRender();
    }
    // Pausa automática (pantalla apagada, otra app, otra pestaña de TsumeVault). Sin reloj solo se
    // detiene la medida y sigue sola al volver.
    function aiClockAutoPause() {
      const g = aiGame;
      if (aiClockOn(g) && g.status === 'playing' && aiToPlay(g) === g.my_color && !g.paused) { g.paused = true; aiSave(); }
      aiClockSync();
    }
    function aiClockText(g) {
      if (!aiClockOn(g) || g.status !== 'playing') return null;
      // Una sola línea que cambia poco entre turnos: mi reloj siempre a la izquierda (clock) y el estado
      // a la derecha (status). Fuera de tiempo basta la barra roja con el reloj en negativo.
      const mine = aiToPlay(g) === g.my_color, a = tcAt(g.tc, g.clk, mine ? aiTurnE(g) : 0), over = a.phase === 'over';
      const clock = `${g.my_color === 'B' ? '●' : '○'} ${tcLabel(a)}`;
      if (!mine) return { clock, status: aiBusy ? 'IA pensando' : 'Turno de la IA', cls: 'clk' + (over ? ' clk-over' : '') };
      if (g.paused) return { clock, status: '⏸ Pausa', cls: 'clk' + (over ? ' clk-over' : '') };
      if (aiEstShown(g)) return null;
      const cls = 'clk ' + (over ? 'clk-over' : g.pending ? 'clk-press' : g.my_color === 'B' ? 'board-hint-black' : 'board-hint-white');
      const lastMv = g.moves[g.moves.length - 1], aiPassed = lastMv && lastMv[1] === 'pass' && lastMv[0] !== g.my_color;
      const wait = aiThinkMs(g);   // PA3
      return { clock, status: (aiPassed ? 'IA pasa · ' : '') + (g.pending ? (g.pending === 'pass' ? 'pasas · pulsa el reloj' : 'pulsa el reloj') : wait ? `⏳ piensa ${Math.ceil(wait / 1000)} s${aiSkipsLeftTxt(g)}` : 'te toca'),
        cls: wait && !g.pending && !over ? 'clk think-wait' : cls };   // PB1: apagada mientras espera
    }
    function aiRenderHint() {
      const hint = document.getElementById('board-hint'), c = aiClockText(aiGame);
      if (!hint || !c || aiError) return false;
      const sp = (cls, t) => { const e = document.createElement('span'); e.className = cls; e.textContent = t; return e; };
      hint.textContent = ''; hint.append(sp('clk-l', c.clock), sp('clk-r', c.status)); hint.className = c.cls;
      return true;
    }
    function aiClockDesc(tc) {
      const dur = (s) => s % 60 ? s + ' s' : s / 60 + ' min';
      return tc && tc.type === 'byoyomi' ? `${dur(tc.main)} + ${tc.periods} × ${tc.period} s`
        : tc && tc.type === 'canadian' ? `${dur(tc.main)} + ${tc.stones} piedras / ${dur(tc.block)}` : 'sin reloj';
    }

    function aiSpokenCountS() { const v = parseInt(lsGet(AI_SPOKEN_KEY), 10); return v >= 0 && v <= 9 ? v : 9; }
    function aiMinThinkS() { const v = parseInt(lsGet(AI_THINK_KEY), 10); return v >= 0 && v <= 120 ? v : 10; }
    function aiMaxSkips() { return aiMaxSkipsOf(lsGet(AI_SKIPS_KEY)); }
    function aiSkipsLeftTxt(g) { const n = aiSkipsLeft(g.skipMax, g.skips); return n == null ? '' : ` · ${n}`; }
    // PA3: en mi turno, mientras no haya pensado el mínimo no puedo poner piedra ni pasar. Lo pensado
    // es aiTurnE: arranca al aparecer la piedra de la IA y se para con la pausa, la estimación y la app oculta.
    function aiThinkMs(g) { return g && g === aiGame && !aiIsHumanLevel(g.level) && aiIsMyTurn() ? aiThinkLeft(aiMinThinkS(), aiTurnE(g), g.thinkSkip) : 0; }
    // Doble toque en la barra "⏳ piensa N s": jugada obvia, se salta la espera de este turno (sin aviso:
    // ya lo sabe). Queda marcado en la jugada (TS[1]) y se cuenta en el histórico. Gastados los de la
    // partida (skipMax), se espera siempre; «← Atrás» no los devuelve.
    function aiSkipThink() {
      const g = aiGame;
      if (!g || !aiIsMyTurn() || g.thinkSkip || aiThinkMs(g) <= 0 || aiSkipsLeft(g.skipMax, g.skips) === 0) return;
      g.thinkSkip = true; g.skips = (g.skips || 0) + 1; aiClk.thinkLock = false;
      aiSave(); aiRender();
    }
    // Aviso al terminar sola la espera: vibración corta y un "tic" generado (respeta sonido y volumen).
    let aiTickCtx = null;
    function aiTickPrime() {
      try {
        const Ctx = window.AudioContext || window.webkitAudioContext; if (!Ctx) return null;
        if (!aiTickCtx) aiTickCtx = new Ctx();
        if (aiTickCtx.state === 'suspended') aiTickCtx.resume().catch(() => { });
        return aiTickCtx;
      } catch (e) { return null; }
    }
    function aiGoCue() {
      try { if (navigator.vibrate) navigator.vibrate(40); } catch (e) { }
      if (!soundEnabled || !(sfxVolume > 0)) return;
      const c = aiTickPrime(); if (!c) return;
      try {
        const t = c.currentTime, o = c.createOscillator(), gn = c.createGain();
        o.type = 'sine'; o.frequency.value = 1320;
        gn.gain.setValueAtTime(0.0001, t);
        gn.gain.exponentialRampToValueAtTime(0.3 * sfxVolume / 100, t + 0.005);
        gn.gain.exponentialRampToValueAtTime(0.0001, t + 0.06);
        o.connect(gn); gn.connect(c.destination); o.start(t); o.stop(t + 0.07);
      } catch (e) { }
    }
    // PB1: destello breve del borde del tablero con el color del jugador cuando ya puede jugar.
    function aiFlashGo(g) {
      const bw = document.getElementById('board-wrap'); if (!bw || !g) return;
      const cls = g.my_color === 'B' ? 'board-go-b' : 'board-go-w';
      bw.classList.remove('board-go-b', 'board-go-w'); void bw.offsetWidth;   // reinicia la animación
      bw.classList.add(cls);
      setTimeout(() => bw.classList.remove(cls), 1100);
    }
    function aiDelayMs() { const v = parseInt(lsGet(AI_DELAY_KEY), 10); return v >= 0 && v <= 10000 ? v : 1000; }
    function aiLoad() { try { const g = JSON.parse(lsGet(AI_GAME_KEY) || 'null'); return g && Array.isArray(g.moves) ? g : null; } catch (e) { return null; } }
    function aiSave() { if (aiGame) lsSet(AI_GAME_KEY, JSON.stringify(aiGame)); else { try { localStorage.removeItem(AI_GAME_KEY); } catch (e) { } } }
    function aiNowIso() { return new Date().toISOString().replace(/\.\d+Z$/, 'Z'); }
    function localAiGameInsert(row) {
      const cols = ['uuid', 'played_at', 'my_color', 'ai_level', 'model', 'handicap', 'rules', 'komi', 'end_type', 'score', 'sgf', 'deleted', 'updated_at'];
      dbExec(`INSERT OR IGNORE INTO ai_games (${cols.join(',')},synced) VALUES (${cols.map(() => '?').join(',')},0)`, cols.map(c => row[c]));
    }

    // Posición actual con reglas reales (captura, ko, sin suicidio).
    function aiPosition(game) {
      const g = new WGo.Game(19);
      for (const v of game.hc_stones) { const p = aiFromGtp(v); g.setStone(p.x, p.y, WGo.B); }
      for (const [c, v] of game.moves) {
        const col = c === 'B' ? WGo.B : WGo.W, p = aiFromGtp(v);
        if (p) g.play(p.x, p.y, col); else g.pass(col);
      }
      return g;
    }
    // Cuadradito de territorio: negro o blanco según el dueño, más opaco cuanto más seguro.
    const AI_OWN_HANDLER = {
      stone: {
        draw: function (a, board) {
          const ctx = this, x = board.getX(a.x), y = board.getY(a.y), h = board.stoneRadius * 0.55;
          ctx.save();
          ctx.globalAlpha = Math.min(1, Math.abs(a.own)) * 0.85;
          ctx.fillStyle = a.own > 0 ? '#ffffff' : '#000000';
          ctx.strokeStyle = a.own > 0 ? '#000000' : '#ffffff';
          ctx.lineWidth = 0.6;
          ctx.fillRect(x - h, y - h, h * 2, h * 2);
          ctx.strokeRect(x - h, y - h, h * 2, h * 2);
          ctx.restore();
        }
      }
    };
    // Contra humano, siempre le toca a alguien de aquí (el color al que le toque).
    function aiIsMyTurn() { return !!aiGame && aiGame.status === 'playing' && !aiBusy && (aiIsHumanLevel(aiGame.level) || aiToPlay(aiGame) === aiGame.my_color); }
    function aiRender() {
      if (!aiGame) { capsHide(); return; }
      if (!wgoBoard || boardSize !== 19) initBoard(19);
      clearBoard();
      const pend = aiGame.status === 'playing' && aiGame.pending && aiGame.pending !== 'pass' ? aiGame.pending : null;   // RL2
      const shown = aiPosition(pend ? Object.assign({}, aiGame, { moves: aiGame.moves.concat([[aiGame.my_color, pend]]) }) : aiGame);
      capsShow(shown);   // capturas de la posición dibujada (con la piedra puesta sin pulsar, si la hay)
      const pos = shown.getPosition();
      for (let x = 0; x < 19; x++) for (let y = 0; y < 19; y++) {
        const v = pos.get(x, y);
        if (v === WGo.B) wgoBoard.addObject({ x, y, c: 1 }); else if (v === WGo.W) wgoBoard.addObject({ x, y, c: -1 });
      }
      const last = aiGame.moves[aiGame.moves.length - 1];
      if (last && aiGame.status === 'playing') { const p = aiFromGtp(last[1]); if (p) wgoBoard.addObject({ x: p.x, y: p.y, type: 'CR' }); }
      if (pend) { const p = aiFromGtp(pend); wgoBoard.addObject({ x: p.x, y: p.y, type: 'TR' }); }   // puesta, sin pulsar el reloj
      for (const v of (aiGame.dead || [])) { const p = aiFromGtp(v); if (p) wgoBoard.addObject({ x: p.x, y: p.y, type: 'MA' }); }
      if (aiEst && aiEst.n === aiGame.moves.length && aiGame.status !== 'scoring' && aiEst.ownership) {   // PA4: también terminada
        for (let y = 0; y < 19; y++) for (let x = 0; x < 19; x++) {
          const o = aiEst.ownership[x + 19 * y], st = pos.get(x, y);
          // vacíos con dueño claro, y piedras que se dan por muertas (dueño contrario a su color)
          const show = st === 0 ? Math.abs(o) >= 0.15 : (st === WGo.B ? o >= 0.5 : o <= -0.5);
          if (show) wgoBoard.addObject({ x, y, type: AI_OWN_HANDLER, own: o });
        }
      }
      aiPendingTap = null;
      aiRenderStatus();
    }
    function aiRenderStatus() {
      const hint = document.getElementById('board-hint'), cb = document.getElementById('comment-box');
      const g = aiGame; if (!g || !hint) return;
      aiRenderCurInfo();
      const toPlay = aiToPlay(g), lastMv = g.moves[g.moves.length - 1], human = aiIsHumanLevel(g.level);
      let txt, cls = '';
      if (g.status === 'done') txt = aiResultText(g);
      else if (g.status === 'scoring') txt = aiBusy ? 'Contando…' : 'Recuento pendiente';
      else if (aiBusy) txt = aiEstimating ? 'Estimando…' : 'La IA está pensando…';
      else if (human) { txt = (toPlay === 'B' ? '● Negras' : '○ Blancas') + ' — juegan'; cls = toPlay === 'B' ? 'board-hint-black' : 'board-hint-white'; }
      else if (toPlay === g.my_color) {
        const wait = aiThinkMs(g);   // PA3
        txt = (toPlay === 'B' ? '● Negras' : '○ Blancas') + (wait ? ` — ⏳ piensa ${Math.ceil(wait / 1000)} s${aiSkipsLeftTxt(g)}` : ' — te toca');
        cls = wait ? 'think-wait' : toPlay === 'B' ? 'board-hint-black' : 'board-hint-white';   // PB1: apagada mientras espera
      }
      else txt = 'Turno de la IA';
      if (g.status === 'playing' && lastMv && lastMv[1] === 'pass') txt += ' · ' + (human ? (lastMv[0] === 'B' ? 'negras han pasado' : 'blancas han pasado') : lastMv[0] === g.my_color ? 'has pasado' : 'la IA ha pasado');
      if (aiEst && aiEst.n === g.moves.length && g.status !== 'scoring' && !aiBusy) {   // PA4: también terminada
        const sc = aiEst.score;
        txt = (g.status === 'done' ? aiResultText(g) + ' · ' : '') + (human ? (sc ? `Estimación: ganan ${sc > 0 ? 'negras' : 'blancas'} por ${Math.abs(sc)}` : 'Estimación: igualado')   // humano: score desde negras
          : sc > 0 ? `Estimación: vas ganando por ${sc}` : sc < 0 ? `Estimación: vas perdiendo por ${-sc}` : 'Estimación: igualado');
        cls = '';
      }
      if (aiError && !aiBusy) { txt = '⚠ ' + aiError + ' — pulsa Reintentar'; cls = ''; }
      hint.textContent = txt;
      hint.className = cls;
      aiClockSync();   // RL2: antes de pintar el reloj, para que refleje el estado nuevo
      if (!(aiError && !aiBusy)) aiRenderHint();
      const pz = document.getElementById('ai-btn-pause');
      pz.style.display = aiClockOn(g) && g.status === 'playing' ? '' : 'none';
      pz.textContent = g.paused ? '▶ Seguir' : '⏸ Pausa';
      const ov = document.getElementById('pause-overlay');   // en pausa no se ve el tablero (como en los problemas)
      const showOv = aiActive && aiClockOn(g) && g.status === 'playing' && !!g.paused;
      if (showOv || ov.dataset.ai === '1') {
        ov.style.display = showOv ? 'flex' : 'none'; ov.dataset.ai = showOv ? '1' : '';
        document.getElementById('board-wrap').style.visibility = showOv ? 'hidden' : 'visible';
      }
      const bw = document.getElementById('board-wrap');   // borde rojo mientras haya un error de conexión
      if (bw) {
        bw.classList.remove('board-ok', 'board-choice'); bw.classList.toggle('board-bad', !!aiError && !aiBusy);
        bw.classList.toggle('board-wait', !(aiError && !aiBusy) && aiActive && aiThinkMs(g) > 0);   // PB1
      }
      const hcTxt = g.handicap > 0 ? `recibes ${g.handicap}` : g.handicap < 0 ? `das ${-g.handicap}` : 'igualada';
      cb.textContent = human ? `Humano · ${g.handicap ? 'H' + g.handicap : 'igualada'} · komi ${g.komi} · ${g.rules === 'chinese' ? 'chinas' : 'japonesas'} · ${g.moves.length} jugadas`
        : `IA ${aiLevelLabel(g.level)} · tú con ${g.my_color === 'B' ? 'negras' : 'blancas'} · ${hcTxt} · komi ${g.komi} · ${g.rules === 'chinese' ? 'chinas' : 'japonesas'} · ${g.moves.length} jugadas` + (aiClockOn(g) ? ` · ⏱ ${aiClockDesc(g.tc)}` : '');
      const busyOrDone = !aiIsMyTurn();
      document.getElementById('ai-btn-pass').disabled = busyOrDone || aiThinkMs(g) > 0;   // PA3
      document.getElementById('ai-btn-resign').disabled = g.status !== 'playing' || aiBusy;
      document.getElementById('ai-btn-discard').disabled = g.status === 'done';
      document.getElementById('ai-btn-back').disabled = g.status !== 'playing' || aiBusy || (human ? !g.moves.length : aiUndoLength(g) == null);
      document.getElementById('ai-btn-est').disabled = g.status === 'scoring' || aiBusy;   // PA4: también con la partida terminada
      const retry = document.getElementById('ai-btn-retry');
      retry.style.display = !aiBusy && aiError && (g.status === 'scoring' || (g.status === 'playing' && toPlay !== g.my_color)) ? '' : 'none';
    }
    function aiRenderCurInfo() {
      const info = document.getElementById('ai-cur-info'), g = aiGame;
      if (!info || !g) return;
      info.textContent = (aiIsHumanLevel(g.level) ? 'Humano' : `IA ${aiLevelLabel(g.level)} · ${g.my_color === 'B' ? 'negras' : 'blancas'}`) + ` · ${g.moves.length} jugadas` + (g.status === 'scoring' ? ' · recuento pendiente' : '');
    }
    function aiResultText(g) {
      if (aiIsHumanLevel(g.level)) return aiHumanResultText(g.end_type, g.score);
      if (g.end_type === 'resign_me') return `Abandonas — derrota (${g.score})`;
      if (g.end_type === 'resign_ai') return `La IA abandona — victoria (+${g.score})`;
      return g.score > 0 ? `Ganas por ${g.score}` : g.score < 0 ? `Pierdes por ${-g.score}` : 'Empate';
    }

    async function aiPost(path, body, timeoutMs) {
      const r = await syncFetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body), signal: AbortSignal.timeout(timeoutMs) });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(data.error || ('HTTP ' + r.status));
      return data;
    }
    function aiPosBody(g) { return { rules: g.rules, komi: g.komi, handicap_stones: g.hc_stones, moves: g.moves }; }

    async function aiRequestMove() {
      const g = aiGame;
      if (!g || g.status !== 'playing' || aiBusy || aiIsHumanLevel(g.level) || aiToPlay(g) === g.my_color) return;
      const tok = aiSetBusy(); aiError = ''; if (aiActive) aiRenderStatus();
      const t0 = Date.now(), color = aiToPlay(g);
      try {
        const data = await aiPost('/ai/move', Object.assign(aiPosBody(g), { level: g.level, to_play: color, handicap: g.handicap }), 120000);
        const wait = aiDelayMs() - (Date.now() - t0);
        if (wait > 0) await new Promise(r => setTimeout(r, wait));
        if (aiGame !== g || g.status !== 'playing') return;   // la partida cambió mientras pensaba
        g.model = data.model || g.model;
        aiClearBusy(tok);
        if (data.move === 'resign') { aiFinish('resign_ai'); return; }
        let aiCaptured = false;
        if (data.move !== 'pass') {
          const p = aiFromGtp(data.move);
          const r = p ? aiPosition(g).play(p.x, p.y, color === 'B' ? WGo.B : WGo.W) : null;
          if (!Array.isArray(r)) throw new Error('jugada ilegal de la IA: ' + data.move);
          aiCaptured = r.length > 0;
        }
        g.moves.push([color, data.move]);
        if (aiToPlay(g) === g.my_color) aiTurnStart(g);   // RL2: mi reloj arranca al aparecer su piedra
        aiSave();
        if (aiActive) { aiRender(); if (data.move !== 'pass') playStoneSound(aiCaptured); }
        if (aiTwoPasses(g)) aiFinish('passes');
      } catch (e) {
        aiError = 'sin respuesta de la IA (' + e.message + ')';
      } finally {
        aiClearBusy(tok);
        if (aiActive) aiRenderStatus();
      }
    }
    function aiPlayMine(vertex) {
      const g = aiGame, color = aiToPlay(g);   // contra la IA, en mi turno = mi color; contra humano, el que toque
      const p = vertex !== 'pass' ? aiFromGtp(vertex) : null;
      const captured = !!p && capturedAny(aiPosition(g).play(p.x, p.y, color === 'B' ? WGo.B : WGo.W));   // antes de añadirla
      g.moves.push([color, vertex]);
      aiSave();
      aiRender();
      if (vertex !== 'pass') playStoneSound(captured);
      if (aiTwoPasses(g)) aiFinish('passes'); else aiRequestMove();
    }
    function aiBoardClick(x, y) {
      if (!aiActive || !aiIsMyTurn()) return;
      if (aiThinkMs(aiGame) > 0) return;   // PA3: aún no ha pensado el mínimo (ni piedra, ni fantasma, ni sonido)
      const c = aiToPlay(aiGame) === 'B' ? WGo.B : WGo.W;
      const placed = aiPosition(aiGame).play(x, y, c);
      if (!Array.isArray(placed)) return;   // ocupada, suicidio o ko
      if (aiClockOn(aiGame)) {   // RL2: la piedra queda puesta; se envía al pulsar el reloj (se puede cambiar antes)
        if (aiGame.paused) return;
        aiGame.pending = aiToGtp(x, y); aiSave(); aiRender();
        playStoneSound(placed.length > 0);
        return;
      }
      if (tapConfirm && !(aiPendingTap && aiPendingTap.x === x && aiPendingTap.y === y)) {
        if (aiPendingTap) wgoBoard.removeObject({ x: aiPendingTap.x, y: aiPendingTap.y, type: 'outline' });
        aiPendingTap = { x, y };
        wgoBoard.addObject({ x, y, c: c === WGo.B ? 1 : -1, type: 'outline' });
        return;
      }
      aiCommit(aiToGtp(x, y));
    }
    function aiBack() {
      const g = aiGame;
      if (!g || g.status !== 'playing' || aiBusy) return;
      // contra humano: sin confirmación, quita la última jugada (de cualquier color), sin límite
      const n = aiIsHumanLevel(g.level) ? (g.moves.length ? g.moves.length - 1 : null) : aiUndoLength(g);
      if (n == null) return;
      if (!aiIsHumanLevel(g.level) && !confirm('¿Deshacer tu última jugada (y la respuesta de la IA)?')) return;
      g.moves.length = n;
      if (Array.isArray(g.tlog)) g.tlog.length = Math.min(g.tlog.length, n);   // RL2: el tiempo gastado no se devuelve (clk y turnSpent siguen)
      g.pending = null;
      aiError = ''; aiEst = null;
      aiSave();
      aiRender();
      aiRequestMove();   // solo actúa si tras deshacer le tocara a la IA (no debería)
    }
    async function aiEstimate() {
      const g = aiGame;
      if (!g || (g.status !== 'playing' && g.status !== 'done') || aiBusy) return;   // PA4: también terminada
      if (aiEst && aiEst.n === g.moves.length) { aiEst = null; aiRender(); return; }   // segundo toque: ocultar
      const tok = aiSetBusy(); aiEstimating = true; aiRenderStatus();
      try {
        const data = await aiPost('/ai/score', Object.assign(aiPosBody(g), { mode: 'estimate' }), 30000);
        if (aiGame === g) aiEst = { n: g.moves.length, score: aiMyScore('passes', data.score_white, g.my_color), ownership: data.ownership || null };
      } catch (e) {
        if (aiGame === g) { const cb = document.getElementById('comment-box'); if (cb) cb.textContent = 'No se pudo estimar (' + e.message + ')'; }
      } finally {
        aiEstimating = false;
        aiClearBusy(tok);
        if (aiActive && aiGame === g) aiRender();
      }
    }
    function aiPass() {
      if (!aiIsMyTurn() || aiThinkMs(aiGame) > 0) return;   // PA3
      if (aiClockOn(aiGame)) { if (!aiGame.paused) { aiGame.pending = 'pass'; aiSave(); aiRender(); } return; }   // RL2: pasar + pulsar
      aiCommit('pass');
    }
    function aiResign() {
      if (!aiGame || aiGame.status !== 'playing' || aiBusy) return;
      if (aiIsHumanLevel(aiGame.level)) {   // abandona el color al que le toca (resign_me = negras)
        const b = aiToPlay(aiGame) === 'B';
        if (confirm(`¿Abandonan ${b ? 'negras' : 'blancas'}?`)) aiFinish(b ? 'resign_me' : 'resign_ai');
        return;
      }
      if (!confirm('¿Abandonar la partida? Cuenta como derrota.')) return;
      aiFinish('resign_me');
    }
    // Descartar: la partida en curso desaparece sin registrarse (ni ai_games ni sync). Una respuesta
    // del servidor que llegue después se ignora: las peticiones comprueban aiGame !== g.
    function aiDiscard() {
      if (!aiGame || aiGame.status === 'done') return;
      if (!confirm('¿Descartar la partida? No contará en el histórico ni en las estadísticas.')) return;
      aiGame = null; aiBusy = false; aiBusyTok = null; aiError = '';
      aiClockSync();   // RL2: para el reloj y quita la pausa
      { const ov = document.getElementById('pause-overlay'); if (ov.dataset.ai === '1') { ov.style.display = 'none'; ov.dataset.ai = ''; } }
      aiSave();
      clearBoard(); capsHide();
      const bw = document.getElementById('board-wrap'); if (bw) { bw.classList.remove('board-bad', 'board-ok', 'board-choice', 'board-wait', 'board-go-b', 'board-go-w'); bw.style.visibility = 'visible'; }   // PB1
      const hint = document.getElementById('board-hint'); if (hint) { hint.textContent = 'Partida descartada'; hint.className = ''; }
      document.getElementById('comment-box').textContent = '';
      aiEst = null;
      ['ai-btn-pass', 'ai-btn-resign', 'ai-btn-discard', 'ai-btn-back', 'ai-btn-est'].forEach(id => { document.getElementById(id).disabled = true; });
      document.getElementById('ai-btn-pause').style.display = 'none';
      document.getElementById('ai-btn-retry').style.display = 'none';
      aiRenderPanel();
      switchToPanel();
    }
    function aiFinish(endType) {
      aiGame.status = 'scoring'; aiGame.end_type = endType;
      aiEst = null;   // PA4: la estimación de antes de terminar no se arrastra al tablero final
      if (aiClk.segStart != null) aiGame.turnSpent = aiTurnE(aiGame);
      aiGame.pending = null; aiGame.paused = false;
      aiClockSync();
      aiSave();
      aiScore();
    }
    async function aiScore() {
      const g = aiGame;
      if (!g || g.status !== 'scoring' || aiBusy) return;
      const tok = aiSetBusy(); aiError = ''; if (aiActive) aiRenderStatus();
      try {
        const mode = g.end_type === 'passes' ? 'final' : 'estimate';
        const data = await aiPost('/ai/score', Object.assign(aiPosBody(g), { mode }), 120000);
        if (aiGame !== g) return;
        const score = aiMyScore(g.end_type, data.score_white, g.my_color), now = aiNowIso();
        const lvl = aiLevelLabel(g.level), human = aiIsHumanLevel(g.level);   // humano: my_color B, score desde negras
        const sgf = aiBuildSgf(g, { endType: g.end_type, score, date: now.slice(0, 10), myName: human ? 'Negras' : 'Jugador', aiName: human ? 'Blancas' : aiIsExtraLevel(g.level) ? lvl : `KataGo ${lvl}` });
        localAiGameInsert({ uuid: g.uuid, played_at: now, my_color: g.my_color, ai_level: g.level,
          model: g.model || (human ? 'human' : g.level.endsWith(':max') ? 'b15c192' : 'humanv0'), handicap: g.handicap, rules: g.rules,
          komi: g.komi, end_type: g.end_type, score, sgf, deleted: 0, updated_at: now });
        // La fila llega a IndexedDB ANTES de marcar la partida terminada en localStorage: si la app se
        // cierra antes, sigue "contando" y al volver a Play se recuenta (INSERT OR IGNORE, mismo uuid).
        // Antes, cerrar justo al terminar podía dejarla terminada en localStorage pero fuera de ai_games.
        saveDBPending = true;
        await flushSaveDB();
        if (aiGame !== g) return;
        g.status = 'done'; g.score = score; g.dead = mode === 'final' ? (data.dead || []) : [];
        aiClearBusy(tok);
        aiSave();
        scheduleSaveDB();
        tryAutoSync(true).catch(() => { });
        if (aiActive) { aiRender(); if (!human) playSound(score > 0 ? 'right' : 'wrong'); aiRenderPanel(); }
        if (playStatsOpen()) renderPlayStats(); // IA4
      } catch (e) {
        aiError = 'no se pudo contar (' + e.message + ')';
      } finally {
        aiClearBusy(tok);
        if (aiActive) aiRenderStatus();
      }
    }
    function aiRetry() { if (!aiGame) return; if (aiGame.status === 'scoring') aiScore(); else aiRequestMove(); }

    // ── panel de la pestaña ──
    function aiFormPrefs() {
      try { return Object.assign({ level: 'katago:rank_15k', hc: 0, holder: 'me', color: 'B', rules: 'japanese' }, JSON.parse(lsGet(AI_FORM_KEY) || '{}')); }
      catch (e) { return { level: 'katago:rank_15k', hc: 0, holder: 'me', color: 'B', rules: 'japanese' }; }
    }
    function aiRenderPanel() {
      const pane = document.getElementById('tab-play'); if (!pane) return;
      const el = (tag, css, text, cls) => { const e = document.createElement(tag); if (css) e.style.cssText = css; if (text != null) e.textContent = text; if (cls) e.className = cls; return e; };
      const opt = (sel, value, label) => { const o = el('option', null, label); o.value = value; sel.appendChild(o); };
      pane.textContent = '';
      const st = el('div', null, null, 'fp-section');
      const avail = !!(aiStatusInfo && aiStatusInfo.available);
      st.appendChild(el('div', `font-family:var(--mono);font-size:10px;color:${avail ? 'var(--ok-bright)' : 'var(--dim2)'};`,
        aiStatusInfo == null ? 'Comprobando el motor…' : avail ? '● Motor disponible' : '○ Motor no disponible (sin conexión o no configurado)'));
      const stb = el('button', 'margin-top:8px;', '📈 Estadísticas', 'fp-btn');   // IA4
      stb.addEventListener('click', () => openPlayStats());
      st.appendChild(stb);
      pane.appendChild(st);
      const g = aiGame;
      if (g && g.status !== 'done') {
        const sec = el('div', null, null, 'fp-section');
        sec.appendChild(el('div', null, 'Partida en curso', 'fp-label'));
        const info = el('div', 'font-family:var(--mono);font-size:10px;color:var(--dim);margin-bottom:6px;');
        info.id = 'ai-cur-info';   // aiRenderStatus lo mantiene al día en cada jugada
        sec.appendChild(info);
        const b = el('button', null, '▶ Ver partida', 'fp-btn');
        b.addEventListener('click', () => { closeMobilePanel(); initBoard(19); aiRender(); switchToBoard(); if (g.status === 'scoring') aiScore(); else aiRequestMove(); });
        sec.appendChild(b);
        sec.appendChild(el('div', 'font-family:var(--mono);font-size:9px;color:var(--dim2);margin-top:6px;', 'Para empezar otra, termina o abandona esta.'));
        pane.appendChild(sec);
        aiRenderCurInfo();
        return;   // una partida a la vez: termínala o abandónala antes de empezar otra
      }
      if (g && g.status === 'done') {
        const sec = el('div', null, null, 'fp-section');
        sec.appendChild(el('div', null, 'Última partida', 'fp-label'));
        sec.appendChild(el('div', `font-family:var(--mono);font-size:10px;color:${aiIsHumanLevel(g.level) ? 'var(--text)' : g.score > 0 ? 'var(--ok-bright)' : 'var(--accent)'};`, `${aiIsHumanLevel(g.level) ? 'Humano' : 'IA ' + aiLevelLabel(g.level)} · ${aiResultText(g)}`));
        const tt = tcHistoryText(tcSgfSummary(aiBuildSgf(g, { endType: g.end_type, score: g.score, date: '', myName: '', aiName: '' }), g.my_color));   // RL4
        if (tt) sec.appendChild(el('div', 'font-family:var(--mono);font-size:10px;color:var(--dim);margin-top:2px;', tt.long));
        const b = el('button', 'margin-top:6px;', '👁 Ver tablero final', 'ctrl-btn');
        b.addEventListener('click', () => { closeMobilePanel(); initBoard(19); aiRender(); switchToBoard(); });
        sec.appendChild(b);
        pane.appendChild(sec);
      }
      const pr = aiFormPrefs();
      const f = el('div', null, null, 'fp-section');
      f.appendChild(el('div', null, 'Nueva partida', 'fp-label'));
      const row = (label, ctl) => { const d = el('div', 'margin-bottom:6px;'); d.appendChild(el('div', 'font-family:var(--mono);font-size:9px;color:var(--dim2);margin-bottom:2px;', label)); d.appendChild(ctl); f.appendChild(d); return ctl; };
      const lvSel = row('Nivel de la IA', el('select', 'margin-bottom:0', null, 'fsel'));
      for (const lv of (avail && aiStatusInfo.levels && aiStatusInfo.levels.length ? aiStatusInfo.levels : aiDefaultLevels())) opt(lvSel, lv, aiLevelLabel(lv));
      opt(lvSel, AI_HUMAN_LEVEL, aiLevelLabel(AI_HUMAN_LEVEL));   // partida contra otro humano en este tablero
      lvSel.value = pr.level; if (!lvSel.value) lvSel.value = 'katago:rank_15k';
      const hcSel = row('Handicap', el('select', 'margin-bottom:0', null, 'fsel'));
      opt(hcSel, '0', 'Sin handicap'); for (let i = 1; i <= 9; i++) opt(hcSel, String(i), i === 1 ? '1 (negras sin komi)' : `${i} piedras`);
      hcSel.value = String(pr.hc);
      const hoSel = row('Lleva el handicap', el('select', 'margin-bottom:0', null, 'fsel'));
      opt(hoSel, 'me', 'Yo (recibo)'); opt(hoSel, 'ai', 'La IA (doy)'); hoSel.value = pr.holder;
      const coSel = row('Mi color', el('select', 'margin-bottom:0', null, 'fsel'));
      opt(coSel, 'B', '● Negras'); opt(coSel, 'W', '○ Blancas'); coSel.value = pr.color;
      const ruSel = row('Reglas', el('select', 'margin-bottom:0', null, 'fsel'));
      opt(ruSel, 'japanese', 'Japonesas'); opt(ruSel, 'chinese', 'Chinas'); ruSel.value = pr.rules;
      const dl = row('Espera mínima de la IA (ms)', el('input', 'cursor:text;margin-bottom:0', null, 'fsel'));
      dl.type = 'number'; dl.min = '0'; dl.max = '10000'; dl.step = '250'; dl.value = String(aiDelayMs());
      dl.addEventListener('change', () => { const v = parseInt(dl.value, 10); if (v >= 0 && v <= 10000) lsSet(AI_DELAY_KEY, String(v)); else dl.value = String(aiDelayMs()); });
      const th = row('Tiempo mínimo para pensar (s) · 0 = sin mínimo', el('input', 'cursor:text;margin-bottom:0', null, 'fsel'));   // PA3
      th.type = 'number'; th.min = '0'; th.max = '120'; th.step = '1'; th.value = String(aiMinThinkS());
      th.addEventListener('change', () => { const v = Number(th.value); if (Number.isInteger(v) && v >= 0 && v <= 120) lsSet(AI_THINK_KEY, String(v)); else th.value = String(aiMinThinkS()); });
      const sk = row('Dobles toques para saltarlo, por partida · vacío = sin límite', el('input', 'cursor:text;margin-bottom:0', null, 'fsel'));
      const skShow = () => { const n = aiMaxSkips(); sk.value = n == null ? '' : String(n); };
      sk.type = 'number'; sk.min = '0'; sk.max = '999'; sk.step = '1'; skShow();
      sk.addEventListener('change', () => { if (!sk.validity.badInput && /^\d{0,3}$/.test(sk.value)) lsSet(AI_SKIPS_KEY, sk.value); skShow(); });
      // RL2: reloj (solo el mío). Se recuerda lo último usado en este dispositivo.
      const cp = aiClockPrefs(); let last = {}; try { last = JSON.parse(lsGet(AI_CLOCK_KEY) || 'null') || {}; } catch (e) { }
      const clSel = row('Reloj', el('select', 'margin-bottom:0', null, 'fsel'));
      opt(clSel, 'none', 'Sin reloj'); opt(clSel, 'byoyomi', 'Byoyomi'); opt(clSel, 'canadian', 'Canadiense'); clSel.value = cp.type;
      const clRow = el('div', 'display:flex;gap:6px;margin-bottom:6px;');
      const num = (label, value, min, max, step) => {
        const d = el('div', 'flex:1;min-width:0;'); d.appendChild(el('div', 'font-family:var(--mono);font-size:9px;color:var(--dim2);margin-bottom:2px;', label));
        const i = el('input', 'cursor:text;margin-bottom:0;width:100%;box-sizing:border-box;', null, 'fsel'); i.type = 'number'; i.min = min; i.max = max; i.step = step; i.value = value;
        d.appendChild(i); clRow.appendChild(d); return i;
      };
      // Cada tipo recuerda sus números (el principal es común); por defecto 10 min + 5 × 30 s o 25 piedras / 10 min
      const base = tcNormalize(Object.assign({ main: 600, periods: 5, period: 30 }, last, { type: 'byoyomi' }));
      const baseC = tcNormalize(Object.assign({ main: 600, stones: 25, block: 600 }, last, { type: 'canadian' }));
      const clMain = num('Principal (min)', String(base.main / 60), '0', '180', 'any');
      const clPer = num('Periodos', String(base.periods), '1', '30', '1');
      const clSec = num('Segundos', String(base.period), '1', '600', '1');
      const clSt = num('Piedras', String(baseC.stones), '1', '50', '1');
      const clBl = num('Bloque (min)', String(baseC.block / 60), '1', '60', 'any');
      f.appendChild(clRow);
      const sync = () => { const h = hcSel.value !== '0'; hoSel.disabled = !h; coSel.disabled = h; hoSel.style.opacity = h ? '' : '.45'; coSel.style.opacity = h ? '.45' : ''; };
      hcSel.addEventListener('change', sync); sync();
      const go = el('button', null, '▶ Empezar', 'fp-btn');
      // Humano: sin color propio, espera, tiempo mínimo ni reloj; se puede empezar sin motor
      const humSync = () => {
        const hu = aiIsHumanLevel(lvSel.value);
        for (const c of [hoSel, coSel, dl, th, sk, clSel]) c.parentNode.style.display = hu ? 'none' : '';
        clRow.style.display = !hu && clSel.value !== 'none' ? 'flex' : 'none';
        const can = clSel.value === 'canadian';
        for (const [i, on] of [[clPer, !can], [clSec, !can], [clSt, can], [clBl, can]]) i.parentNode.style.display = on ? '' : 'none';
        go.disabled = !avail && !hu; go.style.opacity = go.disabled ? '.45' : '';
      };
      lvSel.addEventListener('change', humSync); clSel.addEventListener('change', humSync); humSync();
      go.addEventListener('click', () => {
        const p = { level: lvSel.value, hc: parseInt(hcSel.value, 10), holder: hoSel.value, color: coSel.value, rules: ruSel.value };
        lsSet(AI_FORM_KEY, JSON.stringify(p));
        const raw = { main: Math.round(parseFloat(clMain.value) * 60), periods: clPer.value, period: clSec.value, stones: clSt.value, block: Math.round(parseFloat(clBl.value) * 60) };
        const tc = tcNormalize(Object.assign({ type: clSel.value }, raw));
        const nb = tcNormalize(Object.assign({}, raw, { type: 'byoyomi' })), nc = tcNormalize(Object.assign({}, raw, { type: 'canadian' }));
        lsSet(AI_CLOCK_KEY, JSON.stringify({ type: tc.type, main: nb.main, periods: nb.periods, period: nb.period, stones: nc.stones, block: nc.block }));   // los números de los dos tipos
        p.tc = tc;
        aiStartGame(p);
      });
      f.appendChild(go);
      pane.appendChild(f);
    }
    function aiStartGame(p) {
      const hu = aiIsHumanLevel(p.level);   // contra humano: como si llevara negras, sin reloj
      aiGame = Object.assign(aiNewGame({ level: p.level, handicap: p.hc, holder: hu ? 'me' : p.holder, myColor: hu ? 'B' : p.color, rules: p.rules }),
        { uuid: makeUUID(), started_at: aiNowIso() });
      const tc = !hu && p.tc && p.tc.type !== 'none' ? p.tc : null;   // RL2
      Object.assign(aiGame, { tc, clk: tcStart(tc), tlog: [], turnSpent: 0, paused: false, pending: null, skipMax: aiMaxSkips(), skips: 0 });
      aiClk.segStart = null; aiClk.lastE = 0;
      if (tc) { aiSpeechPrime(); aiClockPreload(aiGame); }   // RL3: el toque de Empezar despierta la voz
      aiError = ''; aiBusy = false; aiBusyTok = null; aiEst = null;
      aiSave();
      closeMobilePanel();
      initBoard(19); aiRender(); switchToBoard();
      aiRenderPanel();
      aiRequestMove();   // si empieza la IA (negras de la IA o handicap ≥2 con la IA de blancas)
    }
    async function aiRefreshStatus() {
      try {
        const r = await syncFetch('/ai/status', { signal: AbortSignal.timeout(8000) });
        aiStatusInfo = r.ok ? await r.json() : { available: false };
        if (aiStatusInfo.labels && typeof aiStatusInfo.labels === 'object') {
          aiLabels = Object.assign({}, aiLabels, aiStatusInfo.labels);
          lsSet(AI_LABELS_KEY, JSON.stringify(aiLabels));
        }
        if (aiStatusInfo.strengths && typeof aiStatusInfo.strengths === 'object') {
          aiStrengths = Object.assign({}, aiStrengths, aiStatusInfo.strengths);
          lsSet(AI_STRENGTHS_KEY, JSON.stringify(aiStrengths));
        }
      } catch (e) { aiStatusInfo = { available: false }; }
      if (aiActive && !(aiGame && aiGame.status !== 'done')) aiRenderPanel();
      if (playStatsOpen()) renderPlayStats();   // estadísticas abiertas antes de llegar el estado: repintar
    }
    function aiEnterTab() {
      aiGame = aiLoad();
      aiClk.segStart = null;
      if (aiClockOn(aiGame) && aiGame.status === 'playing' && aiToPlay(aiGame) === aiGame.my_color) aiGame.paused = true;   // RL2: al volver, en pausa
      if (aiClockOn(aiGame) && aiGame.status === 'playing') aiClockPreload(aiGame);   // RL3
      window._boardClickHandler = aiBoardClick;
      aiRenderPanel();
      if (aiGame) { initBoard(19); aiRender(); }
      aiRefreshStatus();
      // retomar lo que quedó a medias (app cerrada mientras la IA pensaba o contaba)
      if (aiGame && aiGame.status === 'scoring') aiScore(); else aiRequestMove();
    }
    function aiInitControls() {
      document.getElementById('ai-btn-pass').addEventListener('click', aiPass);
      document.getElementById('ai-btn-resign').addEventListener('click', aiResign);
      document.getElementById('ai-btn-discard').addEventListener('click', aiDiscard);
      document.getElementById('ai-btn-back').addEventListener('click', aiBack);
      document.getElementById('ai-btn-est').addEventListener('click', aiEstimate);
      document.getElementById('ai-btn-retry').addEventListener('click', aiRetry);
      document.getElementById('ai-btn-pause').addEventListener('click', aiTogglePause);   // RL2
      let aiHintTap = 0;   // doble toque en la barra durante la espera = saltarla (jugada obvia)
      document.getElementById('board-hint').addEventListener('click', () => {
        if (!aiActive) return;
        aiTickPrime();   // algunos móviles solo dejan sonar después de un toque
        if (aiThinkMs(aiGame) > 0) {
          aiSpeechPrime();
          const now = performance.now();
          if (now - aiHintTap < 400) { aiHintTap = 0; aiSkipThink(); } else aiHintTap = now;
          return;
        }
        aiPress();
      });
      document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'hidden') aiClockAutoPause(); else if (aiActive && aiGame) aiRenderStatus(); });
    }

    // ══ IA4: ESTADÍSTICAS de partidas contra la IA (ventana #ai-stats-overlay) ══
    const AI_STATS_KEY = 'ai_stats_cfg';   // solo en este dispositivo: {target, rules}
    const AI_STATS_OPEN_KEY = 'ai_stats_open';   // PA1: desplegables abiertos {rules, summary} y allRows (rejilla completa)
    function aiStatsOpen() { try { const o = JSON.parse(lsGet(AI_STATS_OPEN_KEY) || '{}'); return o && typeof o === 'object' ? o : {}; } catch (e) { return {}; } }
    function aiStatsCfg() {
      try {
        const c = JSON.parse(lsGet(AI_STATS_KEY) || '{}');
        const rules = Array.isArray(c.rules) && c.rules.length === 3 ? c.rules : AI_CLOSE_RULES;
        return { target: aiRankIdx(c.target) != null ? c.target : 'katago:rank_15k', rules: rules.map(r => ({ n: +r.n, pct: +r.pct, avg: +r.avg })) };
      } catch (e) { return { target: 'katago:rank_15k', rules: AI_CLOSE_RULES.map(r => Object.assign({}, r)) }; }
    }
    function localAiGames() {
      return dbQuery('SELECT uuid, played_at, my_color, ai_level, model, handicap, rules, komi, end_type, score, sgf, deleted, updated_at FROM ai_games WHERE deleted=0 ORDER BY played_at DESC', []);   // RL4: sgf para los tiempos
    }
    function localAiGameDelete(uuid) {
      const r = dbQueryOne('SELECT updated_at FROM ai_games WHERE uuid=?', [uuid]);
      if (!r) return;
      dbExec('UPDATE ai_games SET deleted=1, updated_at=?, synced=0 WHERE uuid=?', [focusStamp(r.updated_at), uuid]);
    }
    // PA2: casilla de la rejilla -> confirmación -> partida con ese rival y handicap; el resto de la
    // configuración, la de por defecto ya guardada (reglas del último formulario, reloj, espera).
    function aiStartFromCell(level, h) {
      const cur = aiLoad();
      if (cur && cur.status !== 'done') { alert('Termina o abandona la partida en curso antes de empezar otra.'); return; }
      const p = aiCellGameParams(localAiGames(), level, h);
      const what = h > 0 ? `recibiendo ${h}` : h < 0 ? `dando ${-h}` : `igualada, con ${p.color === 'B' ? 'negras' : 'blancas'}`;
      if (!confirm(`¿Empezar una partida contra ${aiLevelLabel(p.level)} ${what}?`)) return;
      const pr = aiFormPrefs();
      closePlayStats();
      switchTab('play');
      aiStartGame({ level: p.level, hc: p.hc, holder: p.holder, color: p.color, rules: pr.rules, tc: aiClockPrefs() });
    }
    // PA6: ✓ / ⏳ en el histórico (estado del análisis automático en el servidor). Una petición con
    // las partidas de la lista; mientras quede alguna en cola o calculándose, otra cada 10 s. Sin
    // conexión o con un servidor antiguo no se muestra ningún icono.
    const aiAnSt = { map: {}, timer: null, inflight: false };
    async function aiStatsFetchStatus() {
      if (aiAnSt.timer) { clearTimeout(aiAnSt.timer); aiAnSt.timer = null; }
      if (aiAnSt.inflight || !playStatsOpen() || !db) return;
      const ids = () => [...document.querySelectorAll('#ai-stats-body [data-an-uuid]')].map(e => e.dataset.anUuid).slice(0, 200);   // las de la página a la vista
      const uuids = ids();
      if (!uuids.length) return;
      aiAnSt.inflight = true;
      try { const d = await aiPost('/ai/analysis_status', { uuids }, 10000); aiAnSt.map = (d && d.status) || {}; }
      catch (e) { aiAnSt.map = {}; }
      finally { aiAnSt.inflight = false; }
      aiStatsPaintStatus();
      if (playStatsOpen() && ids().join() !== uuids.join()) return aiStatsFetchStatus();   // se cambió de página mientras respondía
      const pending = Object.values(aiAnSt.map).some(s => s && (s.state === 'queued' || s.state === 'running'));
      if (pending && playStatsOpen()) aiAnSt.timer = setTimeout(aiStatsFetchStatus, 10000);
    }
    function aiStatsPaintStatus() {
      document.querySelectorAll('#ai-stats-body [data-an-uuid]').forEach(sp => {
        const t = anStatusText(aiAnSt.map[sp.dataset.anUuid]);
        sp.textContent = t.icon; sp.title = t.title;
      });
      mgPaintReviewBtns();   // RP6: 🎓 solo en las analizadas
    }
    function renderAiStats() {
      const body = document.getElementById('ai-stats-body'); if (!body || !db) return;
      const el = psEl, title = psTitle;
      const cfg = aiStatsCfg(), t = aiRankIdx(cfg.target), games = localAiGames();
      const cells = aiGrid(games), hc = aiHandicapStatus(cells, t), ladder = aiLadder(games, cfg.rules);
      const lbl = (i) => aiLevelLabel(aiRankLevel(i));
      const fmtH = (h) => h > 0 ? `recibiendo ${h}` : h < 0 ? `dando ${-h}` : 'igualada';
      const scroll = body.scrollTop;
      body.textContent = '';
      // PA1: bloques plegables (cerrados por defecto); se recuerda si se dejaron abiertos
      const openSt = aiStatsOpen();
      const fold = (key, label, css) => {
        const d = el('details', css || 'margin-top:10px;'); d.open = !!openSt[key];
        d.appendChild(el('summary', 'cursor:pointer;font-family:var(--mono);font-size:10px;letter-spacing:.14em;text-transform:uppercase;color:var(--dim);user-select:none;', label));
        d.addEventListener('toggle', () => { const o = aiStatsOpen(); o[key] = d.open; lsSet(AI_STATS_OPEN_KEY, JSON.stringify(o)); });
        return d;
      };

      // ── configuración ──
      const cf = el('div', 'display:flex;flex-wrap:wrap;gap:12px;align-items:flex-end;font-family:var(--mono);font-size:10px;color:var(--dim);');
      const tSel = el('select', 'margin-bottom:0;width:auto;'); tSel.className = 'fsel';
      for (let i = 0; i <= 28; i++) { const o = el('option', null, lbl(i)); o.value = aiRankLevel(i); tSel.appendChild(o); }
      tSel.value = cfg.target;
      const tWrap = el('label', 'display:flex;flex-direction:column;gap:2px;'); tWrap.appendChild(el('span', null, 'Nivel objetivo')); tWrap.appendChild(tSel);
      cf.appendChild(tWrap);
      const rcf = el('div', 'display:flex;flex-wrap:wrap;gap:12px;align-items:flex-end;font-family:var(--mono);font-size:10px;color:var(--dim);margin-top:8px;');   // PA1
      const ruleInputs = cfg.rules.map((r, ri) => {
        const w = el('div', 'display:flex;flex-direction:column;gap:2px;');
        w.appendChild(el('span', null, ri < 2 ? `Cierre ${ri + 1}: a las N` : 'Cierre 3: desde N'));
        const row = el('div', 'display:flex;gap:4px;align-items:center;');
        const mk = (v, min, max, step, suffix) => {
          const i = el('input', 'width:52px;font-family:var(--mono);font-size:10px;background:var(--bg);color:var(--text);border:1px solid var(--border2);padding:3px 4px;border-radius:2px;');
          i.type = 'number'; i.min = min; i.max = max; i.step = step; i.value = v;
          row.appendChild(i); row.appendChild(el('span', null, suffix)); return i;
        };
        const ins = { n: mk(r.n, 1, 99, 1, 'p'), pct: mk(r.pct, 0, 100, 5, '%'), avg: mk(r.avg, -100, 361, 0.5, '>pts') };
        w.appendChild(row); rcf.appendChild(w); return ins;
      });
      const save = () => {
        const rules = ruleInputs.map(x => ({ n: parseInt(x.n.value, 10), pct: parseFloat(x.pct.value), avg: parseFloat(x.avg.value) }));
        if (rules.some(r => !(r.n >= 1) || !(r.pct >= 0 && r.pct <= 100) || !Number.isFinite(r.avg))) { alert('Valores de cierre no válidos.'); renderAiStats(); return; }
        lsSet(AI_STATS_KEY, JSON.stringify({ target: tSel.value, rules }));
        renderAiStats();
      };
      tSel.addEventListener('change', save);
      ruleInputs.forEach(x => Object.values(x).forEach(i => i.addEventListener('change', save)));
      const rst = el('button', null, 'Reglas por defecto'); rst.className = 'ctrl-btn';
      rst.addEventListener('click', () => { lsSet(AI_STATS_KEY, JSON.stringify({ target: tSel.value, rules: AI_CLOSE_RULES })); renderAiStats(); });
      rcf.appendChild(rst);
      body.appendChild(cf);
      const rulesFold = fold('rules', 'Reglas de cierre');   // PA1
      rulesFold.appendChild(rcf);
      body.appendChild(rulesFold);

      // ── resumen: qué falta para superar el nivel objetivo ──
      const sumFold = fold('summary', `Para superar ${lbl(t)}`, 'margin:16px 0 0;');   // PA1
      const own = ladder.find(r => r.i === t);
      const sum = el('div', 'font-family:var(--mono);font-size:11px;color:var(--text);line-height:1.8;');
      sum.appendChild(el('div', `color:${own && own.closed ? 'var(--ok-bright)' : 'var(--gold)'};`,
        own && own.closed ? `✔ Igualadas a ${lbl(t)}: cerrado (regla ${own.closed.rule + 1}, partida ${own.closed.at})`
          : `✘ Igualadas a ${lbl(t)}: ${own ? `${own.n} partidas, ${own.winrate}% victorias, media ${own.avg}` : 'ninguna todavía'} · alterna colores`));
      const pend = hc.filter(r => !r.done);
      const pendEl = el('div', `color:${pend.length ? 'var(--gold)' : 'var(--ok-bright)'};`,
        pend.length ? `✘ Handicaps pendientes (${pend.length}): ` + pend.map(r => `${lbl(r.i)}_H${r.hReq > 0 ? '+' : ''}${r.hReq}`).join(' · ')
          : '✔ Todos los handicaps superados');
      if (pend.length) pendEl.title = pend.map(r => `${lbl(r.i)} ${fmtH(r.hReq)}`).join('\n');   // forma larga al pasar el ratón
      sum.appendChild(pendEl);
      sum.style.marginTop = '8px';
      sumFold.appendChild(sum);
      body.appendChild(sumFold);

      // ── rejilla nivel × handicap (como el Excel: +9 … −9) ──
      const gw = el('div', 'overflow-x:auto;margin-top:16px;');
      const tb = el('table', 'border-collapse:collapse;font-family:var(--mono);font-size:9px;');
      const hs = []; for (let h = 9; h >= -9; h--) hs.push(h);
      const hr = el('tr'); hr.appendChild(el('th', 'padding:2px 6px;color:var(--dim2);font-weight:normal;', 'rival'));
      for (const h of hs) hr.appendChild(el('th', `padding:2px 3px;color:${h === 0 ? 'var(--gold)' : 'var(--dim2)'};font-weight:normal;min-width:26px;`, (h > 0 ? '+' : '') + h));
      tb.appendChild(hr);
      const req = new Map(hc.map(r => [r.i, r]));
      const hidden = new Set(aiHiddenRows(cells, t, new Set(req.keys())));   // rivales que no interesan
      const showAll = !!openSt.allRows;
      // Casilla de la fila "row" (índice de rango o nivel de un motor extra) para el handicap h
      const cellTd = (row, level, name, h, isReq) => {
        const c = cells[row + '|' + h];
        const td = el('td', `padding:2px 3px;text-align:center;border:1px solid ${isReq ? 'var(--gold)' : 'var(--border)'};`);
        if (c) { td.textContent = c.avg; td.title = `${name} ${fmtH(h)}: ${c.n} partida(s), media ${c.avg}`; td.style.background = c.avg > 0 ? 'rgba(92,184,104,.28)' : 'rgba(212,80,48,.22)'; }
        else if (aiCellImplied(cells, row, h)) { td.textContent = '–'; td.style.background = 'rgba(92,184,104,.14)'; td.style.color = 'var(--ok-bright)'; td.title = 'Superada (ya ganaste con un handicap más difícil)'; }
        td.title = (td.title ? td.title + '\n' : '') + `Toca para jugar contra ${name} ${fmtH(h)}`;   // PA2
        td.style.cursor = 'pointer';
        td.addEventListener('click', () => aiStartFromCell(level, h));
        return td;
      };
      for (let i = 0; i <= 28; i++) {
        if (hidden.has(i) && !showAll) continue;
        const tr = el('tr');
        const rs = req.get(i);
        tr.appendChild(el('td', `padding:2px 6px;white-space:nowrap;color:${i === t ? 'var(--gold)' : rs ? (rs.done ? 'var(--ok-bright)' : 'var(--text)') : 'var(--dim2)'};`,
          lbl(i) + (i === t ? ' ◀' : rs && rs.done ? ' ✔' : '')));
        for (const h of hs) tr.appendChild(cellTd(i, aiRankLevel(i), lbl(i), h, rs && rs.hReq === h));
        tb.appendChild(tr);
      }
      tb.appendChild(hr.cloneNode(true));   // cabecera también al final: la rejilla es larga
      // Motores extra (GNU Go, Fuego…): una fila cada uno bajo las de KataGo; no cuentan para superar niveles
      aiExtraLevels(games, aiStatusInfo && aiStatusInfo.levels).filter(lv => showAll || !hidden.has(lv)).forEach((lv, k) => {   // TVREQ-43
        const tr = el('tr', k === 0 ? 'border-top:2px solid var(--border2);' : '');
        const name = el('td', `padding:${k === 0 ? 6 : 2}px 6px 2px;white-space:nowrap;color:var(--text);`, aiLevelLabel(lv));
        const strength = aiLevelStrength(lv, aiStrengths);
        if (strength) {   // tooltip (ratón / S Pen) y, al tocar, la fuerza en pequeño junto al nombre
          name.title = `${aiStrengthText(strength)} (escala del KataGo humano)`;
          name.style.cursor = 'pointer';
          const sp = el('span', 'display:none;margin-left:6px;font-size:10px;color:var(--dim);', aiStrengthText(strength));
          name.appendChild(sp);
          name.addEventListener('click', () => { sp.style.display = sp.style.display === 'none' ? '' : 'none'; });
        }
        tr.appendChild(name);
        for (const h of hs) tr.appendChild(cellTd(lv, lv, aiLevelLabel(lv), h, false));
        tb.appendChild(tr);
      });
      gw.appendChild(tb); body.appendChild(gw);
      if (hidden.size) {
        const tg = el('button', 'margin-top:6px;', showAll ? 'Ocultar los rivales que no interesan' : `Mostrar todos (${hidden.size} ocultos)`);
        tg.className = 'ctrl-btn';
        tg.title = 'Ocultos: los rivales que ya ganas dando 9 (también los motores) y los de KataGo a más de 3 rangos de lo más fuerte que has ganado (sin partidas)';
        tg.addEventListener('click', () => { const o = aiStatsOpen(); o.allRows = !showAll; lsSet(AI_STATS_OPEN_KEY, JSON.stringify(o)); renderAiStats(); });
        body.appendChild(tg);
      }

      // ── escalera de igualadas ──
      body.appendChild(title('Igualadas por nivel'));
      if (!ladder.length) body.appendChild(el('div', 'font-family:var(--mono);font-size:10px;color:var(--dim2);', 'Sin partidas igualadas todavía.'));
      else {
        const lt = el('table', 'border-collapse:collapse;font-family:var(--mono);font-size:10px;');
        const h2 = el('tr');
        for (const x of ['Nivel', 'Partidas', 'Victorias', 'Winrate', 'Media', 'Cerrado']) h2.appendChild(el('th', 'padding:3px 8px;color:var(--dim);font-weight:normal;text-align:right;', x));
        lt.appendChild(h2);
        for (const r of ladder) {
          const tr = el('tr', r.i === t ? 'background:rgba(212,168,74,.08);' : '');
          for (const v of [lbl(r.i), r.n, r.wins, r.winrate + '%', r.avg, r.closed ? '✔' : '—'])
            tr.appendChild(el('td', `padding:3px 8px;text-align:right;color:${r.closed ? 'var(--ok-bright)' : 'var(--text)'};`, v));
          lt.appendChild(tr);
        }
        body.appendChild(lt);
      }

      // ── histórico ──
      const cards = games.map(g => mgCardAi(g, aiLevelLabel));
      const entries = gsFromAi(games, localMetrics());
      gsRender(body, entries, cards, false);   // ES3
      mgRenderHistory(body, cards, (uuid) => { localAiGameDelete(uuid); scheduleSaveDB(); tryAutoSync(true).catch(() => { }); renderAiStats(); }, entries, false);
      body.scrollTop = scroll;
      aiStatsPaintStatus();   // PA6: con lo último consultado (se refresca aparte)
    }
