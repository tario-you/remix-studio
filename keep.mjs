// node keep.mjs [PORT]: keeps the studio up. Whenever nothing answers on the port, start the server again.
import net from 'node:net';
import path from 'node:path';
import { spawn } from 'node:child_process';
const port = Number(process.argv[2] || 4317),
  dir = import.meta.dirname;
let own = null;
const check = () => {
  if (own) return;
  const s = net.connect(port, '127.0.0.1');
  s.on('connect', () => s.destroy());
  s.on('error', () => {
    if (own) return;
    own = spawn(process.execPath, [path.join(dir, 'server.mjs'), String(port)], { cwd: dir, stdio: 'ignore' });
    own.on('exit', () => (own = null));
  });
};
for (const k of ['SIGTERM', 'SIGINT']) process.on(k, () => (own?.kill(), process.exit()));
check();
setInterval(check, 2000);
