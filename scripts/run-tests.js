/**
 * Cross-platform test runner for Forge.
 * Detects local Python virtualenv and runs the 4 consolidated pytest suites.
 */
const { spawnSync } = require('child_process');
const path = require('path');
const fs = require('fs');

const rootDir = path.resolve(__dirname, '..');
const backendDir = path.join(rootDir, 'python_backend');

const candidates = [
  path.join(backendDir, '.venv', 'bin', 'python'),
  path.join(backendDir, '.venv', 'Scripts', 'python.exe'),
  process.platform === 'win32' ? 'python' : 'python3',
  'python',
];

const pythonBin = candidates.find((c) =>
  path.isAbsolute(c) ? fs.existsSync(c) : spawnSync(c, ['--version'], { stdio: 'ignore' }).status === 0
);

if (!pythonBin) {
  console.error('[test-runner] Error: Could not locate Python executable.');
  process.exit(1);
}

const env = {
  ...process.env,
  PYTHONPATH: backendDir + (process.env.PYTHONPATH ? path.delimiter + process.env.PYTHONPATH : ''),
};

const testFiles = [
  path.join(backendDir, 'tests', 'test_graph.py'),
  path.join(backendDir, 'tests', 'test_storage.py'),
  path.join(backendDir, 'tests', 'test_rag.py'),
  path.join(backendDir, 'tests', 'test_security.py'),
];

console.log(`[test-runner] Using Python: ${pythonBin}`);
const res = spawnSync(pythonBin, ['-m', 'pytest', '-v', ...testFiles], {
  cwd: backendDir,
  env,
  stdio: 'inherit',
});
process.exit(res.status ?? 1);
