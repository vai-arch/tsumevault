// Free: 'Only visible chapters' no descarta los capitulos marcados a mano (🧩 lista tambien los ocultos).
// Ejecuta el freeFilteredProblems real de tsumevault.html.  Uso: node tests/test_free_visible.js
const fs = require('fs'), path = require('path');
const html = fs.readFileSync(path.join(__dirname, '..', 'tsumevault.html'), 'utf8');
const i = html.indexOf('function freeFilteredProblems(');
let k = html.indexOf('{', i), d = 0;
for (; ; k++) { if (html[k] === '{') d++; if (html[k] === '}' && --d === 0) break; }
const src = html.slice(i, k + 1);

const CH = { 1: 1, 2: 0, 3: 0 };                                  // capitulo -> mostrar
const PROBS = [[10, 1], [20, 2], [21, 2], [30, 3]].map(([problem_id, ch]) => ({ source: 'guo_juan', problem_id, ch }));
function run({ visible, chaps = [], focus = '' }) {
  const v = { 'fp-col': '207', 'fp-order': 'seq', 'fp-focus': focus };
  const document = {
    getElementById: id => ({ value: v[id] || '', checked: id === 'fp-visible' ? visible : false }),
    querySelectorAll: q => q.startsWith('#fp-chap-list') ? chaps.map(c => ({ value: String(c) })) : [],
  };
  const localGetProblems = (s, o) => PROBS.filter(p => (!o.chapter_ids || o.chapter_ids.includes(p.ch)) && (!o.onlyVisible || CH[p.ch]));
  const localFocusChapters = () => [{ state: 'work', chapter_id: 3 }];
  const dbQuery = () => [{ id: 1 }, { id: 2 }, { id: 3 }];
  return new Function('document', 'localGetProblems', 'localFocusChapters', 'dbQuery', 'currentSource', 'localGetStruggling',
    src + '; return freeFilteredProblems();')(document, localGetProblems, localFocusChapters, dbQuery, 'guo_juan', () => [])
    .problems.map(p => p.problem_id).join();
}
let bad = 0;
const check = (n, got, want) => { const ok = got === want; if (!ok) bad++; console.log((ok ? 'PASS ' : 'FAIL ') + n + (ok ? '' : `  (${got} en vez de ${want})`)); };
check('solo visibles, capitulo oculto marcado: salen sus problemas', run({ visible: true, chaps: [2] }), '20,21');
check('solo visibles, uno visible y uno oculto marcados: salen los dos', run({ visible: true, chaps: [1, 2] }), '10,20,21');
check('solo visibles, nada marcado: solo los visibles', run({ visible: true }), '10');
check('sin el filtro, nada marcado: todos', run({ visible: false }), '10,20,21,30');
check('sin el filtro, marcado: solo ese', run({ visible: false, chaps: [2] }), '20,21');
check('Focus: sus capitulos, aunque esten ocultos', run({ visible: true, focus: 'x' }), '30');
console.log(bad ? `${bad} FALLOS` : 'TODO OK'); process.exit(bad ? 1 : 0);
