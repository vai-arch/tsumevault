// Reproductor de lecciones: saltos de 5 s (botones y teclado) y velocidad recordada.
// Ejecuta el código real de player.html con un <audio> y un DOM de mentira.
//
//     node tests/test_player_speed.js
const vm = require('vm');
const fs = require('fs'), path = require('path');
let FAILS = 0, N = 0;
function check(name, cond, extra) { N++; console.log((cond ? 'PASS ' : 'FAIL ') + name + (!cond && extra ? '  ' + extra : '')); if (!cond) FAILS++; }

const html = fs.readFileSync(path.join(__dirname, '..', 'player.html'), 'utf8');
const main = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(m => m[1]).sort((a, b) => b.length - a.length)[0];
// Trozo del script entre "function seekTo" y el fin del bloque de velocidad (setSpeed(speedLoad());)
const a = main.indexOf('// Salta a t (s)'), b = main.indexOf('setSpeed(speedLoad());');
if (a < 0 || b < 0) throw new Error('no se encuentra el bloque de saltos/velocidad en player.html');
const block = main.slice(a, b + 'setSpeed(speedLoad());'.length);
const keySrc = main.slice(main.indexOf("window.addEventListener('keydown'"), main.indexOf('// Resize'));

function env(stored) {
  const els = {}, cls = id => {
    const set = new Set();
    return { toggle: (c, on) => (on ? set.add(c) : set.delete(c)), contains: c => set.has(c) };
  };
  const el = id => els[id] || (els[id] = { id, classList: cls(id), handlers: {}, addEventListener(t, f) { this.handlers[t] = f; },
    getBoundingClientRect: () => ({ left: 0, width: 100 }) });
  const store = stored === undefined ? {} : { player_speed: stored };
  const audio = { duration: 100, currentTime: 0, playbackRate: 1, defaultPlaybackRate: 1,
    load() { this.playbackRate = this.defaultPlaybackRate; } };   // comportamiento del estándar HTML
  const synced = [], keyHandlers = {};
  const ctx = {
    audio, Math, String, parseFloat,
    document: { getElementById: el },
    localStorage: { getItem: k => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = v; } },
    window: { addEventListener: (t, f) => { keyHandlers[t] = f; } },
    isReady: true, currentIdx: 7,
    syncToAudio: t => synced.push(t),
  };
  vm.createContext(ctx);
  vm.runInContext('var isReady = this.isReady, currentIdx = this.currentIdx;\n' + block + '\n' + keySrc +
    '\nthis.st = () => ({ isReady, currentIdx }); this.setReady = v => { isReady = v; };', ctx);
  return { ctx, els, audio, store, synced, keyHandlers };
}

// ---------- saltos ----------
{
  const E = env();
  E.audio.currentTime = 50;
  E.els['btn-back5'].handlers.click();
  check('↺5 retrocede 5 s', E.audio.currentTime === 45, String(E.audio.currentTime));
  check('el salto fuerza redibujar (currentIdx = -1) y sincroniza en t', E.ctx.st().currentIdx === -1 && E.synced.at(-1) === 45, JSON.stringify(E.synced));
  E.els['btn-fwd5'].handlers.click();
  check('↻5 avanza 5 s', E.audio.currentTime === 50);
  E.audio.currentTime = 3; E.els['btn-back5'].handlers.click();
  check('↺5 no baja de 0', E.audio.currentTime === 0);
  E.audio.currentTime = 98; E.els['btn-fwd5'].handlers.click();
  check('↻5 no pasa del final', E.audio.currentTime === 100);
  E.audio.currentTime = 50;
  E.keyHandlers.keydown({ code: 'ArrowLeft', preventDefault() {} });
  check('← salta 5 s (antes 10)', E.audio.currentTime === 45, String(E.audio.currentTime));
  E.keyHandlers.keydown({ code: 'ArrowRight', preventDefault() {} });
  check('→ salta 5 s (antes 10)', E.audio.currentTime === 50, String(E.audio.currentTime));
  E.els['prog-wrap'].handlers.click({ clientX: 25, currentTarget: E.els['prog-wrap'] });
  check('la barra de progreso usa el mismo camino (25 % → 25 s)', E.audio.currentTime === 25 && E.synced.at(-1) === 25);
  const n = E.synced.length; E.ctx.setReady(false); E.audio.currentTime = 50;
  E.els['btn-fwd5'].handlers.click();
  check('sin lección lista el salto no hace nada', E.audio.currentTime === 50 && E.synced.length === n);
}

// ---------- velocidad ----------
{
  const E = env();
  check('sin velocidad guardada arranca en 1×', E.audio.playbackRate === 1 && E.els['btn-norm'].classList.contains('active'));
  E.els['btn-fast'].handlers.click();
  check('1.25× se aplica, se marca y se guarda',
    E.audio.playbackRate === 1.25 && E.els['btn-fast'].classList.contains('active') && !E.els['btn-norm'].classList.contains('active') && E.store.player_speed === '1.25');
  E.audio.load();
  check('la velocidad sobrevive a audio.load() (cambio de lección)', E.audio.playbackRate === 1.25, String(E.audio.playbackRate));
}
{
  const E = env('0.75');
  check('arranca con la velocidad guardada (0.75×)', E.audio.playbackRate === 0.75 && E.els['btn-slow'].classList.contains('active'));
  check('arrancar no reescribe lo guardado', E.store.player_speed === '0.75');
}
{
  const E = env('1.5');
  check('un 1.5 guardado (ya no existe) cae a 1×', E.audio.playbackRate === 1 && E.els['btn-norm'].classList.contains('active'));
  check('anti-vacío: no hay botón de 1.5×', !html.includes('1.5×') && html.includes('1.25×'));
}

console.log(`\n${N - FAILS}/${N} PASS`);
process.exit(FAILS ? 1 : 0);
