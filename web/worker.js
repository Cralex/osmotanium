// The web converter's worker (a module worker): runs the converter in Pyodide, away from the page.
// The page sends {type: 'convert', image: File, fonts: [File], hypercard: [File], debug, fixQuirks, hashes};
// the worker answers with {type: 'log'}, {type: 'status'}, then {type: 'done', zip, name, edition}
// or {type: 'error'}. site.json (written by tools/build-web.sh) names everything it loads.

let pyodide = null;
let site = null;

function post(msg, transfer) { self.postMessage(msg, transfer || []); }
function status(text) { post({ type: 'status', text }); }
function url(path) { return new URL(path, self.location).href; }

async function setup() {
  site = await (await fetch(url('site.json'), { cache: 'no-cache' })).json();
  status('Loading Python (about 15 MB, once)...');
  const { loadPyodide } = await import(`https://cdn.jsdelivr.net/pyodide/v${site.pyodide}/full/pyodide.mjs`);
  pyodide = await loadPyodide();
  pyodide.setStdout({ batched: (line) => post({ type: 'log', text: line }) });
  pyodide.setStderr({ batched: (line) => post({ type: 'log', text: line }) });
  status('Loading the converter...');
  await pyodide.loadPackage(['pillow', 'micropip']);
  const micropip = pyodide.pyimport('micropip');
  await micropip.install(site.wheels.map(url));
  const conv = await (await fetch(url(site.converter))).arrayBuffer();
  pyodide.unpackArchive(conv, 'zip', { extractDir: '/osmotanium' });
  pyodide.FS.writeFile('/osmotanium/convert.py',
    new Uint8Array(await (await fetch(url('convert.py'))).arrayBuffer()));
  pyodide.runPython("import sys; sys.path.insert(0, '/osmotanium')");
}

// Each file gets its own read-only mount: the converter reads it from the browser's copy, and
// files with the same name don't clash.
let mounts = 0;
function mount(file) {
  const dir = `/in/${mounts++}`;
  pyodide.FS.mkdirTree(dir);
  pyodide.FS.mount(pyodide.FS.filesystems.WORKERFS, { files: [file] }, dir);
  return `${dir}/${file.name}`;
}

async function convert(msg) {
  if (!pyodide) await setup();
  const conv = pyodide.pyimport('convert');
  status('Converting (a minute or a few)...');
  const edition = conv.convert(mount(msg.image), (msg.fonts || []).map(mount),
    (msg.hypercard || []).map(mount), !!msg.fixQuirks);
  const key = msg.debug ? `${edition}-debug` : edition;
  const player = site.players[key];
  if (!player) throw new Error(`This site has no player for ${conv.folder(edition)} (${key}) yet.`);
  status('Packing the game folder...');
  const buf = new Uint8Array(await (await fetch(url(player))).arrayBuffer());
  pyodide.FS.writeFile('/tmp/player.zip', buf);
  const sums = conv.package(edition, '/tmp/player.zip', '/tmp/game.zip', !!msg.hashes);
  const hashes = sums.toJs({ dict_converter: Object.fromEntries });
  sums.destroy();
  const zip = pyodide.FS.readFile('/tmp/game.zip');
  pyodide.FS.unlink('/tmp/game.zip');
  pyodide.FS.unlink('/tmp/player.zip');
  const name = `${conv.folder(edition)}${msg.fixQuirks ? ' fixed' : ''}${msg.debug ? ' debug' : ''} (Osmotanium ${site.version}).zip`;
  conv.destroy();
  post({ type: 'done', zip, name, edition, hashes }, [zip.buffer]);
}

self.onmessage = async (e) => {
  try {
    if (e.data.type === 'convert') await convert(e.data);
  } catch (err) {
    post({ type: 'error', text: String(err && err.message || err) });
  }
};
