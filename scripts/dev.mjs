import { spawn } from 'node:child_process';

const pythonCmd = process.platform === 'win32' ? 'python' : 'python3';
const npmCmd = process.platform === 'win32' ? 'npm.cmd' : 'npm';

let frontend = null;
let shuttingDown = false;

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

function cleanup(code = 0) {
  if (shuttingDown) {
    return;
  }
  shuttingDown = true;

  if (frontend && !frontend.killed) {
    frontend.kill();
  }

  if (backend && !backend.killed) {
    backend.kill();
  }

  process.exit(code);
}

const backend = spawn(pythonCmd, ['main.py'], {
  stdio: 'inherit',
  shell: false,
});

backend.on('exit', (code) => {
  cleanup(code ?? 0);
});

process.on('SIGINT', () => cleanup(0));
process.on('SIGTERM', () => cleanup(0));

await sleep(3500);

frontend = spawn(npmCmd, ['run', 'dev:web'], {
  stdio: 'inherit',
  shell: false,
});

frontend.on('exit', (code) => {
  cleanup(code ?? 0);
});
