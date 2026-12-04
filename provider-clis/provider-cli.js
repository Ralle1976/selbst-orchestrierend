#!/usr/bin/env node
/*
 * Provider CLI wrapper for the selbst-orchestrierend orchestrator.
 *
 * The orchestrator talks to AI providers through small Node programs that live
 * in ORCHESTRATOR_CLI_DIR (default: ~/.claude/commands) and are named after the
 * provider they serve:
 *
 *   gemini-cli   -> calls the `gemini` CLI
 *   qwen-cli     -> calls the `qwen` CLI
 *   kimi-cli     -> calls the `kimi` CLI
 *
 * Install one file under each of those names; the wrapper derives the provider
 * from its own filename, so the same file serves all three.
 *
 * Contract (see docs/provider-cli.md):
 *   stdin  : {"prompt": "<text>", "model": "<name>", "yolo": true}
 *   stdout : one line of JSON, {"success": true, "output": "<text>"}
 *   exit   : 0 on success, non-zero on failure
 *
 * The provider is started directly, without a shell. A prompt that travels
 * through cmd.exe would be interpreted as shell syntax, so a batch file is
 * refused with an explanation instead.
 */
'use strict';

const fs = require('fs');
const path = require('path');
const { spawnSync } = require('child_process');

// Provider -> the command line that is actually executed.
const PROVIDERS = {
  gemini: { command: 'gemini', args: ['--model'] },
  qwen: { command: 'qwen', args: ['--model'] },
  kimi: { command: 'kimi', args: ['--model'] },
};

const IS_WINDOWS = process.platform === 'win32';

function readStdin() {
  try {
    return fs.readFileSync(0, 'utf8');
  } catch (err) {
    return '';
  }
}

function fail(message) {
  process.stderr.write(String(message) + '\n');
  process.stdout.write(JSON.stringify({ success: false, error: String(message) }) + '\n');
  process.exit(1);
}

function providerName() {
  const self = process.argv[1] || '';
  const base = self.replace(/\\/g, '/').split('/').pop() || '';
  return base.replace(/-cli$/, '');
}

function pathEntries() {
  return (process.env.PATH || '').split(path.delimiter).filter(Boolean);
}

function findOnPath(command, extensions) {
  for (const dir of pathEntries()) {
    for (const extension of extensions) {
      const candidate = path.join(dir, command + extension);
      try {
        if (fs.statSync(candidate).isFile()) {
          return candidate;
        }
      } catch (err) {
        // Not readable - keep looking.
      }
    }
  }
  return null;
}

function resolveCommand(command) {
  // A native executable can be started directly. A batch file cannot: Windows
  // would need cmd.exe, and the prompt would then be parsed as shell syntax.
  const native = IS_WINDOWS ? findOnPath(command, ['.exe', '.com']) : findOnPath(command, ['']);
  if (native) {
    return { path: native, batch: null };
  }
  const batch = IS_WINDOWS ? findOnPath(command, ['.cmd', '.bat']) : null;
  return { path: command, batch: batch };
}

function main() {
  const name = providerName();
  const provider = PROVIDERS[name];
  if (!provider) {
    fail(
      'Unknown provider wrapper "' + name + '". Expected one of: ' +
      Object.keys(PROVIDERS).map(function (key) { return key + '-cli'; }).join(', ')
    );
  }

  let request = {};
  try {
    request = JSON.parse(readStdin() || '{}');
  } catch (err) {
    fail('Request on stdin was not valid JSON: ' + err.message);
  }

  const prompt = typeof request.prompt === 'string' ? request.prompt : '';
  if (!prompt.trim()) {
    fail('Request contained no "prompt" field.');
  }

  const resolved = resolveCommand(provider.command);
  if (resolved.batch) {
    fail(
      provider.command + ' is a Windows batch wrapper (' + resolved.batch + ') and cannot be ' +
      'started without a shell. Run the orchestrator from Git Bash or WSL, where the provider ' +
      'is a normal executable, or install a native executable for it.'
    );
  }

  const args = provider.args.slice();
  if (request.model) {
    args.push(request.model);
  }
  if (request.yolo === true || request.approval_mode === 'yolo') {
    args.push('--yolo');
  }
  args.push('-p', prompt);

  const result = spawnSync(resolved.path, args, {
    encoding: 'utf8',
    maxBuffer: 64 * 1024 * 1024,
    timeout: 170000,
  });

  if (result.error) {
    fail(provider.command + ' could not be started: ' + result.error.message);
  }
  if (result.status !== 0) {
    const stderr = (result.stderr || '').trim();
    fail(stderr || provider.command + ' exited with status ' + result.status + '.');
  }

  const output = (result.stdout || '').trim();
  process.stdout.write(JSON.stringify({ success: true, output: output }) + '\n');
  process.exit(0);
}

main();
