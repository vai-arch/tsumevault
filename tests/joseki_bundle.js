// ── function jsXform( ──
    function jsXform(m, t) {
      if (m === 'pass') return m;
      let x = m.charCodeAt(0) - 97, y = m.charCodeAt(1) - 97;
      if (t & 4) { const s = x; x = y; y = s; }
      if (t & 1) x = 18 - x;
      if (t & 2) y = 18 - y;
      return String.fromCharCode(97 + x) + String.fromCharCode(97 + y);
    }

// ── function jsXformInv( ──
    function jsXformInv(m, t) {
      if (m === 'pass') return m;
      let x = m.charCodeAt(0) - 97, y = m.charCodeAt(1) - 97;
      if (t & 2) y = 18 - y;
      if (t & 1) x = 18 - x;
      if (t & 4) { const s = x; x = y; y = s; }
      return String.fromCharCode(97 + x) + String.fromCharCode(97 + y);
    }

// ── function jsMarkInfo( ──
    function jsMarkInfo(n) {
      if (n.ctx) return { sym: '◆', color: '#a07cd8', kind: 'context' };   // J3.2: nodo de contexto (piedras añadidas)
      if (n.it && !n.implicit) return { sym: '?', color: '#4a8fe7', kind: 'whatif' };
      if (n.q === 'bad') return { sym: '✕', color: '#d45030', kind: 'bad' };
      if (n.q === 'doubtful') return { sym: '▲', color: '#e0a030', kind: 'doubtful' };
      if (n.te) return { sym: '★', color: '#5cb868', kind: 'tesuji' };
      return { sym: '●', color: '#5cb868', kind: 'good' };
    }

// ── function jsOptions( ──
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

// ── function jsIsEndpoint( ──
    function jsIsEndpoint(node) {
      if (node.implicit) return false;
      return !(node.ch || []).some(k => !k.it);
    }

// ── function jsSignal( ──
    function jsSignal(node) {
      return { bad: node.q === 'bad', end: jsIsEndpoint(node) };
    }

// ── function jsNamePath( ──
    function jsNamePath(stack) {
      return stack.filter(n => n.name).map(n => n.name);
    }

// ── function jsGhostsVisible( ──
    function jsGhostsVisible(opts, showAll) {
      return !!showAll || opts.filter(o => !o.ctx).length >= 2;
    }

// ── function jsNumbers( ──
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

// ── function jsXy( ──
    function jsXy(m) { return { x: m.charCodeAt(0) - 97, y: m.charCodeAt(1) - 97 }; }

// ── function jsIsCleanNode( ──
    function jsIsCleanNode(n) { return !n.it && n.q !== 'bad' && n.q !== 'doubtful'; }

// ── function jsIsCleanLeaf( ──
    function jsIsCleanLeaf(stack) {
      if (!stack.length) return false;
      const last = stack[stack.length - 1];
      return !last.ctx && jsIsEndpoint(last) && stack.every(jsIsCleanNode) && jsTenukis(stack).length <= 1;   // JA: con 2+ tenukis no es realista
    }

// ── function jsOppSym( ──
    function jsOppSym(t) { return t ^ 3; }

// ── function jsBranchPoints( ──
    function jsBranchPoints(stack) {
      const out = [];
      for (const n of stack) {
        if (n.ctx) { for (const c of ['B', 'W']) for (const m of (n.ctx[c] || [])) out.push(m); }
        else if (n.m !== 'pass') out.push(n.m);
      }
      return out;
    }

// ── function jsOverlaps( ──
    function jsOverlaps(stack, t, tp = jsOppSym(t)) {
      const pts = jsBranchPoints(stack);
      const a = pts.map(m => jsXy(jsXform(m, t))), b = pts.map(m => jsXy(jsXform(m, tp)));
      return a.some(p => b.some(q => Math.abs(p.x - q.x) <= 1 && Math.abs(p.y - q.y) <= 1));
    }

// ── function jsMirrorSym( ──
    function jsMirrorSym(t, stack) {
      const p = jsXy(jsBranchPoints(stack)[0]);
      return t ^ ((p.x > 9) === (p.y > 9) ? 4 : 7);
    }

// ── function jsSymmetricUntil( ──
    function jsSymmetricUntil(stack, idx) {
      const t = jsMirrorSym(0, stack), same = m => jsXform(m, t) === m;
      return stack.slice(0, idx).every(n => n.ctx ? ['B', 'W'].every(c => (n.ctx[c] || []).every(m => n.ctx[c].includes(jsXform(m, t)))) : n.m === 'pass' || same(n.m));
    }

// ── function jsPrCheck( ──
    function jsPrCheck(stack, idx, m) {
      const cur = stack[idx];
      if (cur && !cur.ctx && cur.m === m) return 'ok';
      if (m === 'pass') return 'wrong';
      for (let j = idx + 1; j < stack.length; j++) if (!stack[j].ctx && stack[j].m === m) return 'later';
      return 'wrong';
    }

// ── function jsMoveNumberAt( ──
    function jsMoveNumberAt(stack, i) {
      if (stack[i].ctx) return 0;
      let n = 0;
      for (let j = 0; j <= i; j++) if (!stack[j].ctx) n++;
      return n;
    }

// ── function jsPrNextMode( ──
    function jsPrNextMode(mode) { return mode === 'B' ? 'W' : mode === 'W' ? 'BW' : 'B'; }

// ── function jsCleanLeaves( ──
    function jsCleanLeaves(node, prefix) {
      const out = [];
      (function walk(n, st) {
        if (st.length && jsIsCleanLeaf(st)) out.push(st);
        for (const k of (n.ch || [])) if (jsIsCleanNode(k)) walk(k, st.concat([k]));
      })(node, prefix.slice());
      return out;
    }

// ── function jsSente( ──
    function jsSente(stack) {
      for (let i = stack.length - 1; i >= 0; i--) if (!stack[i].ctx) return stack[i].c === 'B' ? 'W' : 'B';
      return 'B';
    }

// ── function jsTenukis( ──
    function jsTenukis(stack) { return stack.filter(n => !n.ctx && n.m === 'pass').map(n => n.c); }

// ── function jsCaptured( ──
    function jsCaptured(stack, onBoard) { return jsNumbers(stack, (m, c) => !onBoard(m, c)); }

// ── function jsHintText( ──
    function jsHintText(file, names, tail, budget) {
      const full = names.concat(tail).join(' · ') || file;
      let kept = names.slice();
      while (kept.length > 1 && kept.join(' · ').length > budget) kept.shift();
      const head = kept.length < names.length ? ['…'].concat(kept) : kept;
      return { text: head.concat(tail).join(' · ') || file, full };
    }