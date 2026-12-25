import { spawn } from 'node:child_process';
import { existsSync } from 'node:fs';
import { resolve } from 'node:path';

const apps = [
  { name: 'app', dir: resolve('app') },
  { name: 'landing', dir: resolve('landing') },
];

for (const a of apps) {
  if (!existsSync(resolve(a.dir, 'node_modules'))) {
    console.log(`[${a.name}] Installing dependencies...`);
    await new Promise((res, rej) => {
      const p = spawn('npm', ['install'], { cwd: a.dir, stdio: 'inherit', shell: true });
      p.on('exit', (code) => (code === 0 ? res() : rej(new Error(`npm install failed in ${a.name}`))));
    });
  }
}

const children = apps.map((a) =>
  spawn('npm', ['run', 'dev'], { cwd: a.dir, stdio: 'inherit', shell: true }),
);

const stop = () => {
  for (const child of children) child.kill('SIGINT');
  process.exit(0);
};

process.on('SIGINT', stop);
process.on('SIGTERM', stop);
