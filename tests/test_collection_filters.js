// Filtros de Collections: All sources independiente de Needs work, Max difficulty guardado y
// mantenido al cambiar de fuente, aviso cuando no queda nada y ⊞ All que abre / ⊟ All que
// cierra. Ejecuta el código real de tsumevault.html con un DOM y una BD simulados.
//
//     node tests/test_collection_filters.js
const vm = require('vm');
const { pageSource } = require('./page_source.js');
let FAILS = 0, N = 0;
function check(name, cond, extra) { N++; console.log((cond ? 'PASS ' : 'FAIL ') + name + (!cond && extra ? '  ' + extra : '')); if (!cond) FAILS++; }

const html = pageSource();
const src = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(m => m[1]).sort((a, b) => b.length - a.length)[0];

// Extrae una función de nivel superior por su nombre, con su "async" si lo tiene.
function fnSource(name) {
  let a = src.indexOf('function ' + name + '(');
  if (a < 0) return null;
  if (src.slice(a - 6, a) === 'async ') a -= 6;
  let i = src.indexOf(') {', a) + 2, depth = 0;
  for (; i < src.length; i++) { if (src[i] === '{') depth++; else if (src[i] === '}' && --depth === 0) break; }
  return src.slice(a, i + 1);
}
// Cuerpo del listener de un elemento: getElementById('<id>').addEventListener('<ev>', ...)
function listenerSource(id, ev) {
  const a = src.indexOf(`document.getElementById('${id}').addEventListener('${ev}'`);
  if (a < 0) return null;
  let i = src.indexOf('{', a), depth = 0;
  for (; i < src.length; i++) { if (src[i] === '{') depth++; else if (src[i] === '}' && --depth === 0) break; }
  return src.slice(a, i + 1);
}

// ---------- DOM mínimo ----------
class El {
  constructor(tag, doc) { this.tagName = tag; this.doc = doc; this.children = []; this.parent = null; this.style = {}; this.dataset = {};
    this._cls = new Set(); this.id = ''; this.value = ''; this.checked = false; this.disabled = false; this.textContent = ''; this.title = '';
    const self = this;
    this.classList = { add: c => self._cls.add(c), remove: c => self._cls.delete(c), contains: c => self._cls.has(c),
      toggle: (c, on) => { (on === undefined ? !self._cls.has(c) : on) ? self._cls.add(c) : self._cls.delete(c); } };
    this.options = []; }
  set className(v) { this._cls = new Set(v.split(/\s+/).filter(Boolean)); }
  get className() { return [...this._cls].join(' '); }
  set innerHTML(v) { if (v === '' || /^<option value="">All<\/option>$/.test(v)) { this.children.forEach(c => c.parent = null); this.children = []; this.options = [];
    if (v) this.appendChild(Object.assign(this.doc.createElement('option'), { value: '', textContent: 'All' })); } else throw new Error('innerHTML no soportado: ' + v.slice(0, 40)); }
  appendChild(c) { c.parent = this; this.children.push(c); if (c.tagName === 'option') this.options.push(c); return c; }
  remove() { if (!this.parent) return; const p = this.parent; p.children = p.children.filter(x => x !== this); p.options = p.options.filter(x => x !== this); this.parent = null; }
  get nextElementSibling() { if (!this.parent) return null; const k = this.parent.children; return k[k.indexOf(this) + 1] || null; }
  _all() { const out = []; for (const c of this.children) { out.push(c); out.push(...c._all()); } return out; }
  _match(part) { return part[0] === '#' ? this.id === part.slice(1) : part[0] === '.' ? this._cls.has(part.slice(1)) : this.tagName === part; }
  querySelectorAll(sel) {
    const parts = sel.trim().split(/\s+/); let ctx = [this];
    for (const p of parts) ctx = [...new Set(ctx.flatMap(e => e._all().filter(x => x._match(p))))];
    return ctx;
  }
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
}
// El valor de un <select> solo puede ser el de una opción existente, como en el navegador.
class Select extends El {
  set value(v) { this._v = (this.options || []).some(o => String(o.value) === String(v)) ? String(v) : (this.options && this.options[0] ? String(this.options[0].value) : ''); }
  get value() { return this._v === undefined ? '' : this._v; }
}
function makeDoc() {
  const doc = { createElement: t => new El(t, doc), getElementById: id => doc.root.querySelector('#' + id),
    querySelectorAll: sel => doc.root.querySelectorAll(sel), querySelector: sel => doc.root.querySelector(sel) };
  doc.root = new El('body', doc);
  const add = (el, id) => { el.id = id; doc.root.appendChild(el); return el; };
  add(new El('input', doc), 'cf-needs-work');
  const scope = new Select('select', doc); scope.options = ['current', 'all', 'pure', 'lessons', 'special'].map(v => ({ value: v, title: '' })); scope.value = 'current';
  add(scope, 'cf-src-scope');
  add(new El('select', doc), 'source-sel');
  add(new El('button', doc), 'btn-expand-all');
  add(new El('div', doc), 'col-list');
  const sel = new Select('select', doc); sel.options = []; add(sel, 'cf-diff');
  return doc;
}

// ---------- BD simulada ----------
// chapters: {id, source, set_id, diff_avg, mostrar, visible?}  (visible:false = todos sus problemas ocultos, TVREQ-76)
function makeDb(chapters) {
  return function dbQuery(sql, params = []) {
    if (/SELECT DISTINCT diff_avg FROM chapters/.test(sql)) {
      const rows = chapters.filter(c => c.diff_avg != null && (!/source IN \(/.test(sql) || params.includes(c.source)));
      return [...new Set(rows.map(c => c.diff_avg))].sort((a, b) => a - b).map(d => ({ diff_avg: d }));
    }
    if (/SELECT source,set_id,COUNT\(\*\) AS n FROM chapters/.test(sql)) {
      let rows = chapters; let p = 0;
      if (/diff_avg <= \?/.test(sql)) { const max = params[p++]; rows = rows.filter(c => c.diff_avg != null && c.diff_avg <= max); }
      if (/mostrar=1/.test(sql)) rows = rows.filter(c => c.mostrar);
      if (/EXISTS \(SELECT 1 FROM problems/.test(sql)) rows = rows.filter(c => c.visible !== false);
      const m = new Map(); for (const c of rows) { const k = c.source + '|' + c.set_id; m.set(k, (m.get(k) || 0) + 1); }
      return [...m].map(([k, n]) => ({ source: k.split('|')[0], set_id: Number(k.split('|')[1]), n }));
    }
    if (/SELECT source,set_id,id FROM chapters WHERE EXISTS \(SELECT 1 FROM problems/.test(sql))   // TVREQ-76: needs work
      return chapters.filter(c => c.visible !== false).map(c => ({ source: c.source, set_id: c.set_id, id: c.id }));
    if (/SELECT DISTINCT source FROM collections/.test(sql)) return [...new Set(chapters.map(c => c.source))].map(source => ({ source }));
    throw new Error('SQL no simulado: ' + sql);
  };
}

const FN = ['cfSrcScope', 'cfMultiSource', 'cfViewSources', 'initSrcScopeTitles', 'savedSrcScope', 'sourceGroupRank', 'sortSourcesByGroup', 'syncAllSourcesUI', 'populateCollectionDiffFilter', 'applyCollectionFilters', 'cfChapterDone',
  'visibleColItems', 'allVisibleExpanded', 'paintExpandAllBtn', 'toggleCollection', 'expandAllVisible', 'diffLabel'];
for (const f of FN) check(`función ${f} encontrada`, !!fnSource(f));
// Constantes de nivel superior que usan las funciones extraídas
const CONSTS = (src.match(/^\s*const CH_HAS_VISIBLE = .*$/m) || [''])[0].replace(/^\s*const /, 'var ')
  + '\n' + (src.match(/const SOURCE_GROUPS = \[[\s\S]*?\n\s*\];/) || [''])[0]
  + '\n' + (src.match(/const CF_SCOPE_GROUPS = .*/) || [''])[0];
check('constante CH_HAS_VISIBLE encontrada', CONSTS.includes('EXISTS'));

function makeCtx({ chapters = [], cols = [], storage = {}, editMostrar = false, source = 'a' } = {}) {
  const doc = makeDoc(), store = { ...storage };
  const ctx = {
    document: doc, editMostrar, chaptersCache: {}, viewCollections: cols, lastRunStatsAll: {}, PCT_GREEN: 90,
    currentSource: source, CF_MAXDIFF_KEY: 'cf_max_diff', CF_SCOPE_KEY: 'cf_src_scope', CF_ALLSRC_KEY: 'cf_all_sources', Math, Number, String, Map, Set, Object,
    cfFreshLoose: () => ctx.freshLoose || new Map(),   // FC22: los datos, en test_focus.js; aquí, qué hace el filtro con ellos
    colKey: (s, id) => `${s}|${id}`, dbQuery: makeDb(chapters), store,
    lsGet: k => (k in store ? store[k] : null), lsSet: (k, v) => { store[k] = String(v); },
    renderChapterList: async (col, chapDiv) => {   // pinta los capítulos de la colección (sin plantillas)
      const key = `${col.source}|${col.set_id}`; ctx.chaptersCache[key] = chapters.filter(c => c.source === col.source && c.set_id === col.set_id);
      for (const ch of ctx.chaptersCache[key]) {
        const ci = doc.createElement('div'); ci.className = 'chap-item'; ci.dataset.diffAvg = ch.diff_avg ?? '';
        const chk = doc.createElement('input'); chk.className = 'chap-mostrar-chk'; chk.dataset.chapid = String(ch.id);
        ci.appendChild(chk); chapDiv.appendChild(ci);
      }
    },
  };
  vm.createContext(ctx);
  vm.runInContext(CONSTS + '\n' + FN.map(fnSource).join('\n'), ctx);
  // Colecciones en la lista (estructura que pinta renderCollectionsList)
  const list = doc.getElementById('col-list');
  for (const c of cols) {
    const it = doc.createElement('div'); it.className = 'col-item'; it.dataset.key = `${c.source}|${c.set_id}`;
    const cd = doc.createElement('div'); cd.className = 'col-chapters'; it.appendChild(cd); list.appendChild(it);
  }
  return ctx;
}
const items = ctx => ctx.document.getElementById('col-list').querySelectorAll('.col-item');
const visible = ctx => items(ctx).filter(i => !i.classList.contains('hidden')).map(i => i.dataset.key);

const J = x => JSON.stringify(x);
// 1. HTML: el check All sources pasa a ser un selector de fuentes
const scopeHtml = html.match(/<select[^>]*id="cf-src-scope"[^>]*>[\s\S]*?<\/select>/);
check('selector de fuentes en el HTML con sus 5 opciones (current primero)', !!scopeHtml
  && J([...scopeHtml[0].matchAll(/<option value="([^"]+)"/g)].map(m => m[1])) === J(['current', 'all', 'pure', 'lessons', 'special']), scopeHtml && scopeHtml[0]);
check('ya no queda el check All sources', !/id="cf-all-sources"/.test(html));
check('el selector tiene tooltip', !!scopeHtml && /title="[^"]+"/.test(scopeHtml[0]));

// 2. Selector de fuentes: fuentes de cada opción, atenuado del desplegable y persistencia
{
  const chapters = ['tsumego_hero', 'go_problems', 'guo_juan', 'awesome_lessons', 'joseki', 'zz_nueva'].map((sr, i) => ({ id: i + 1, source: sr, set_id: 1, diff_avg: 100 * (i + 1), mostrar: 1 }));
  const ctx = makeCtx({ chapters, source: 'guo_juan' });
  const sc = ctx.document.getElementById('cf-src-scope');
  const srcs = v => { sc.value = v; return J(vm.runInContext('cfViewSources()', ctx)); };
  check('current: solo la fuente de arriba', srcs('current') === J(['guo_juan']) && vm.runInContext('cfMultiSource()', ctx) === false);
  check('all: todas, en orden de grupos y las sin grupo al final', srcs('all') === J(['go_problems', 'tsumego_hero', 'awesome_lessons', 'guo_juan', 'joseki', 'zz_nueva']), srcs('all'));
  check('pure: solo las de problemas puros', srcs('pure') === J(['go_problems', 'tsumego_hero']) && vm.runInContext('cfMultiSource()', ctx) === true);
  check('lessons', srcs('lessons') === J(['awesome_lessons', 'guo_juan']));
  check('special (una fuente sin grupo no sale)', srcs('special') === J(['joseki']));
  sc.value = 'lessons'; vm.runInContext('populateCollectionDiffFilter()', ctx);
  check('Max difficulty ofrece solo los niveles de las fuentes de la opción', ctx.document.getElementById('cf-diff').options.map(o => o.value).join() === ',300,400', ctx.document.getElementById('cf-diff').options.map(o => o.value).join());
  vm.runInContext('syncAllSourcesUI()', ctx);
  check('vista multi-fuente atenúa el desplegable de fuente', ctx.document.getElementById('source-sel').style.opacity === '.5');
  sc.value = 'current'; vm.runInContext('syncAllSourcesUI()', ctx);
  check('current no lo atenúa', ctx.document.getElementById('source-sel').style.opacity === '');
  vm.runInContext('initSrcScopeTitles()', ctx);
  check('tooltip de cada grupo con sus fuentes', sc.options.find(o => o.value === 'lessons').title === 'awesome_lessons, guo_juan' && /tsumego_hero/.test(sc.options.find(o => o.value === 'pure').title));
  const saved = st => vm.runInContext('savedSrcScope()', makeCtx({ storage: st }));
  check('guardado: se restaura la opción', saved({ cf_src_scope: 'special' }) === 'special');
  check('migración: check antiguo marcado → all', saved({ cf_all_sources: '1' }) === 'all');
  check('migración: check antiguo desmarcado o nada → current', saved({ cf_all_sources: '0' }) === 'current' && saved({}) === 'current');
  check('el valor nuevo manda sobre el check antiguo, y uno inválido se ignora', saved({ cf_src_scope: 'pure', cf_all_sources: '1' }) === 'pure' && saved({ cf_src_scope: 'zz', cf_all_sources: '1' }) === 'all');
  const h = listenerSource('cf-src-scope', 'change');
  check('el listener del selector guarda la opción y recarga', !!h && /lsSet\(CF_SCOPE_KEY/.test(h) && h.includes('loadCollections'), h);
  const hn = listenerSource('cf-needs-work', 'change');
  check('el listener de Needs work no toca el selector de fuentes', !!hn && hn.includes('CF_NEEDS_KEY') && !/cf-src-scope|CF_SCOPE_KEY|syncAllSourcesUI/.test(hn), hn);
}

// 3. Max difficulty guardado y mantenido
{
  const chapters = [
    { id: 1, source: 'a', set_id: 1, diff_avg: 500, mostrar: 1 },
    { id: 2, source: 'a', set_id: 1, diff_avg: 900, mostrar: 1 },
    { id: 3, source: 'b', set_id: 1, diff_avg: 700, mostrar: 1 },
    { id: 4, source: 'b', set_id: 1, diff_avg: 1300, mostrar: 1 },
  ];
  const ctx = makeCtx({ chapters, storage: { cf_max_diff: '900' } });
  const sel = ctx.document.getElementById('cf-diff');
  vm.runInContext('populateCollectionDiffFilter()', ctx);
  check('restaura el tope guardado (existe en la fuente)', sel.value === '900', sel.value);
  check('la lista de la fuente a no se duplica', sel.options.map(o => o.value).join() === ',500,900', sel.options.map(o => o.value).join());
  ctx.currentSource = 'b';
  vm.runInContext('populateCollectionDiffFilter()', ctx);
  check('al cambiar a una fuente sin ese nivel, el tope se añade a la lista', sel.options.map(o => o.value).join() === ',700,900,1300', sel.options.map(o => o.value).join());
  check('… y sigue seleccionado', sel.value === '900', sel.value);
  check('… con su etiqueta de nivel', sel.options.find(o => String(o.value) === '900').textContent === '12k');
  const e = makeCtx({ chapters });
  vm.runInContext('populateCollectionDiffFilter()', e);
  check('sin nada guardado queda en All', e.document.getElementById('cf-diff').value === '');
  const h = listenerSource('cf-diff', 'change');
  check('el listener de Max difficulty guarda el valor', !!h && /lsSet\(CF_MAXDIFF_KEY/.test(h) && h.includes('applyCollectionFilters'), h);
  const lc = fnSource('loadCollections');
  check('loadCollections rellena el tope antes de pintar la lista', !!lc && lc.indexOf('populateCollectionDiffFilter()') >= 0 && lc.indexOf('populateCollectionDiffFilter()') < lc.indexOf('renderCollectionsList()'));
}

// 3b. FC22: Needs work enseña un capítulo en verde si tiene problemas nuevos
async function section3b() {
  const chapters = [{ id: 1, source: 'a', set_id: 1, diff_avg: 500, mostrar: 1 }, { id: 2, source: 'a', set_id: 1, diff_avg: 500, mostrar: 1 }], cols = [{ source: 'a', set_id: 1 }];
  for (const expanded of [false, true]) {
    const ctx = makeCtx({ chapters, cols }), tag = expanded ? 'abierta' : 'cerrada';
    ctx.lastRunStatsAll = { 'a|1': { by_chapter: { 1: { pct: 100 }, 2: { pct: 95 } } } };
    vm.runInContext('populateCollectionDiffFilter()', ctx); if (expanded) await vm.runInContext('expandAllVisible()', ctx);
    ctx.document.getElementById('cf-needs-work').checked = true;
    vm.runInContext('applyCollectionFilters()', ctx); check(`(${tag}) todo en verde y sin nuevos: oculta`, !visible(ctx).includes('a|1'));
    ctx.freshLoose = new Map([[2, 3]]);
    vm.runInContext('applyCollectionFilters()', ctx); check(`(${tag}) en verde pero con nuevos: visible`, visible(ctx).includes('a|1'));
    if (expanded) check('(abierta) y dentro, solo ese capítulo', ctx.document.getElementById('col-list').querySelectorAll('.chap-item').map(c => c.style.display).join() === 'none,');
  }
}

// 4. Filtro combinado dificultad + visibilidad, y aviso de vacío
async function section4() {
  const chapters = [
    // colección a|1: el capítulo fácil está oculto y el visible es demasiado difícil → no debe salir
    { id: 1, source: 'a', set_id: 1, diff_avg: 500, mostrar: 0 },
    { id: 2, source: 'a', set_id: 1, diff_avg: 1500, mostrar: 1 },
    // colección a|2: tiene un capítulo fácil y visible → sale
    { id: 3, source: 'a', set_id: 2, diff_avg: 600, mostrar: 1 },
  ];
  const cols = [{ source: 'a', set_id: 1 }, { source: 'a', set_id: 2 }];
  for (const expanded of [false, true]) {
    const ctx = makeCtx({ chapters, cols, storage: { cf_max_diff: '900' } });
    vm.runInContext('populateCollectionDiffFilter()', ctx);
    if (expanded) { await vm.runInContext('expandAllVisible()', ctx); check('(abiertas) los capítulos están realmente pintados', ctx.document.getElementById('col-list').querySelectorAll('.chap-item').length === 3); }
    vm.runInContext('applyCollectionFilters()', ctx);
    const tag = expanded ? 'abiertas' : 'cerradas';
    check(`(${tag}) colección sin ningún capítulo que cumpla ambos filtros a la vez: oculta`, !visible(ctx).includes('a|1'), visible(ctx).join());
    check(`(${tag}) colección con un capítulo que cumple: visible`, visible(ctx).includes('a|2'), visible(ctx).join());
    check(`(${tag}) con algo visible no hay aviso de vacío`, !ctx.document.getElementById('col-empty'));
  }
  {
    // Caché de capítulos presente pero lista sin pintar (colección cerrada): usa la caché
    const c = makeCtx({ chapters, cols, storage: { cf_max_diff: '900' } });
    c.chaptersCache['a|1'] = chapters.filter(ch => ch.set_id === 1);
    c.chaptersCache['a|2'] = chapters.filter(ch => ch.set_id === 2);
    vm.runInContext('populateCollectionDiffFilter(); applyCollectionFilters()', c);
    check('(caché, sin pintar) no hay capítulos pintados', c.document.getElementById('col-list').querySelectorAll('.chap-item').length === 0);
    check('(caché, sin pintar) colección sin capítulo que cumpla ambos filtros: oculta', !visible(c).includes('a|1') && visible(c).includes('a|2'), visible(c).join());
  }
  {
    // Needs work + tope 12k: el capítulo fácil ya está en verde y el otro es más difícil que el tope
    // (sin intentar). No queda nada pendiente hasta 12k → la colección no debe salir.
    const chs = [{ id: 7, source: 'a', set_id: 1, diff_avg: 500, mostrar: 1 }, { id: 8, source: 'a', set_id: 1, diff_avg: 1500, mostrar: 1 }];
    const c = makeCtx({ chapters: chs, cols: [{ source: 'a', set_id: 1 }], storage: { cf_max_diff: '900' } });
    c.document.getElementById('cf-needs-work').checked = true;
    c.lastRunStatsAll['a|1'] = { by_chapter: { 7: { pct: 100 } } };
    vm.runInContext('populateCollectionDiffFilter()', c);
    await vm.runInContext('expandAllVisible()', c);
    check('(needs work) capítulos pintados', c.document.getElementById('col-list').querySelectorAll('.chap-item').length === 2);
    check('(needs work) nada pendiente hasta el tope: colección oculta y aviso', visible(c).length === 0 && !!c.document.getElementById('col-empty'), visible(c).join());
  }
  // ── TVREQ-76: capítulos con todos sus problemas ocultos (visible:false) no cuentan para la colección ──
  {
    // Tope 12k, colección cerrada: el único capítulo dentro del tope está vacío → la colección no sale
    const chs = [{ id: 21, source: 'a', set_id: 1, diff_avg: 500, mostrar: 1, visible: false }, { id: 22, source: 'a', set_id: 1, diff_avg: 1500, mostrar: 1 },
                 { id: 23, source: 'a', set_id: 2, diff_avg: 500, mostrar: 1 }];
    const c = makeCtx({ chapters: chs, cols: [{ source: 'a', set_id: 1 }, { source: 'a', set_id: 2 }], storage: { cf_max_diff: '900' } });
    vm.runInContext('populateCollectionDiffFilter(); applyCollectionFilters()', c);
    check('(76) sin pintar: colección cuyo único capítulo dentro del tope está vacío: oculta', !visible(c).includes('a|1') && visible(c).includes('a|2'), visible(c).join());
  }
  {
    // Needs work, colección cerrada: un capítulo en verde y otro vacío sin intentar → no queda nada pendiente
    const chs = [{ id: 31, source: 'a', set_id: 1, diff_avg: 500, mostrar: 1 }, { id: 32, source: 'a', set_id: 1, diff_avg: 500, mostrar: 1, visible: false }];
    const c = makeCtx({ chapters: chs, cols: [{ source: 'a', set_id: 1 }] });
    c.document.getElementById('cf-needs-work').checked = true;
    c.lastRunStatsAll['a|1'] = { by_chapter: { 31: { pct: 100 } } };
    vm.runInContext('populateCollectionDiffFilter(); applyCollectionFilters()', c);
    check('(76) needs work: el capítulo vacío sin intentar no la mantiene a la vista', !visible(c).includes('a|1'), visible(c).join());
  }
  {
    // Needs work: el capítulo vacío tiene stats antiguas en rojo; el otro está en verde → oculta
    const chs = [{ id: 41, source: 'a', set_id: 1, diff_avg: 500, mostrar: 1 }, { id: 42, source: 'a', set_id: 1, diff_avg: 500, mostrar: 1, visible: false }];
    const c = makeCtx({ chapters: chs, cols: [{ source: 'a', set_id: 1 }] });
    c.document.getElementById('cf-needs-work').checked = true;
    c.lastRunStatsAll['a|1'] = { by_chapter: { 41: { pct: 100 }, 42: { pct: 20 } } };
    vm.runInContext('populateCollectionDiffFilter(); applyCollectionFilters()', c);
    check('(76) needs work: las stats antiguas de un capítulo vacío no cuentan', !visible(c).includes('a|1'), visible(c).join());
    // anti-vacío: si el capítulo vacío vuelve a tener problemas visibles, la colección sí sale (está en rojo)
    const c2 = makeCtx({ chapters: chs.map(ch => ({ ...ch, visible: true })), cols: [{ source: 'a', set_id: 1 }] });
    c2.document.getElementById('cf-needs-work').checked = true;
    c2.lastRunStatsAll['a|1'] = { by_chapter: { 41: { pct: 100 }, 42: { pct: 20 } } };
    vm.runInContext('populateCollectionDiffFilter(); applyCollectionFilters()', c2);
    check('(76) anti-vacío: con el capítulo visible y en rojo, la colección sale', visible(c2).includes('a|1'), visible(c2).join());
  }
  const ctx = makeCtx({ chapters, cols, storage: { cf_max_diff: '500' } });
  vm.runInContext('populateCollectionDiffFilter()', ctx);
  vm.runInContext('applyCollectionFilters()', ctx);
  const em = ctx.document.getElementById('col-empty');
  check('sin nada que cumpla: lista vacía con aviso', visible(ctx).length === 0 && !!em && /No hay capítulos que cumplan los filtros/.test(em.textContent));
  vm.runInContext('applyCollectionFilters()', ctx);
  check('el aviso no se duplica', ctx.document.getElementById('col-list').querySelectorAll('#col-empty').length === 1);
  ctx.editMostrar = true;   // ✎: se ven también los capítulos ocultos → a|1 vuelve a cumplir
  vm.runInContext('applyCollectionFilters()', ctx);
  check('al volver a haber algo, el aviso desaparece', visible(ctx).includes('a|1') && !ctx.document.getElementById('col-empty'), visible(ctx).join());
}

// 5. ⊞ All abre / ⊟ All cierra
async function section5() {
  const chapters = [{ id: 1, source: 'a', set_id: 1, diff_avg: 500, mostrar: 1 }, { id: 2, source: 'a', set_id: 2, diff_avg: 600, mostrar: 1 }];
  const cols = [{ source: 'a', set_id: 1 }, { source: 'a', set_id: 2 }];
  const ctx = makeCtx({ chapters, cols });
  vm.runInContext('populateCollectionDiffFilter(); applyCollectionFilters()', ctx);
  const btn = ctx.document.getElementById('btn-expand-all');
  check('con colecciones cerradas el botón ofrece abrir', btn.textContent === '⊞ All' && btn.title === 'Abrir todas', btn.textContent);
  const click = listenerSource('btn-expand-all', 'click');
  check('listener de ⊞ All encontrado', !!click && click.includes('allVisibleExpanded()'));
  const body = click.slice(click.indexOf('async () =>') + 'async () =>'.length);
  const run = () => vm.runInContext(`(async () => ${body})()`, ctx);
  {
    await run();
    check('primera pulsación: abre todas', items(ctx).every(i => i.classList.contains('expanded')));
    check('… y el botón pasa a ⊟ All / Cerrar todas', btn.textContent === '⊟ All' && btn.title === 'Cerrar todas', btn.textContent);
    await run();
    check('segunda pulsación: cierra todas', items(ctx).every(i => !i.classList.contains('expanded')));
    check('… y el botón vuelve a ⊞ All', btn.textContent === '⊞ All');
    const it = items(ctx);
    await vm.runInContext('toggleCollection', ctx)(cols[0], it[0]);
    check('abrir una a mano con otra cerrada: sigue ⊞ All', btn.textContent === '⊞ All');
    await vm.runInContext('toggleCollection', ctx)(cols[1], it[1]);
    check('abrir a mano la última: pasa a ⊟ All', btn.textContent === '⊟ All');
    await vm.runInContext('toggleCollection', ctx)(cols[1], it[1]);
    check('cerrar una a mano: vuelve a ⊞ All', btn.textContent === '⊞ All');
  }
}
(async () => {
  await section3b(); await section4();
  await section5();
  console.log(`\n${N - FAILS}/${N} PASS`);
  process.exit(FAILS ? 1 : 0);
})();
