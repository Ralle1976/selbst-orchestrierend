#!/usr/bin/env node
/*
 * Provider stand-in for the offline self test.
 *
 * It implements the provider contract of `provider-cli.js` exactly - same
 * request on stdin, same one line of JSON on stdout - but answers with a
 * deterministic plan instead of calling a model. That makes the whole
 * orchestrator loop (prompt building, marker extraction, validation, plan
 * writing, task counting) verifiable on a machine without an account.
 *
 * It is NOT a mock inside the production code: it is a separate program
 * that the orchestrator starts exactly like the real provider CLI.
 *
 * Contract (see docs/provider-cli.md):
 *   stdin  : {"prompt": "<text>", "model": "<name>", "yolo": true}
 *   stdout : one line of JSON, {"success": true, "output": "<text>"}
 *   exit   : 0 on success, non-zero on failure
 */
'use strict';

const fs = require('fs');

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

function taskFromPrompt(prompt) {
  const match = prompt.match(/AUFGABE VOM USER:\n([^\n]*)/);
  return match && match[1].trim() ? match[1].trim() : 'Aufgabe aus dem Prompt';
}

let request = {};
try {
  request = JSON.parse(readStdin() || '{}');
} catch (err) {
  fail('Request on stdin was not valid JSON: ' + err.message);
}

if (typeof request.prompt !== 'string' || !request.prompt.trim()) {
  fail('Request contained no "prompt" field.');
}

const task = taskFromPrompt(request.prompt);

const output = [
  '---PROMPT_MD_START---',
  '# Selbsttest',
  '',
  '## Ziel',
  task,
  '',
  '## Kontext aus vorherigen Sessions',
  '(offline Selbsttest - kein echtes Modell)',
  '',
  '## Aktuelle Anforderungen',
  '1. Die Anforderung aus dem Prompt umsetzen',
  '2. Das Ergebnis pruefbar machen',
  '',
  '## Technische Vorgaben',
  '- Aendert sich an der bestehenden Struktur',
  '- Jeder Schritt ist nachvollziehbar',
  '',
  '## Exit-Kriterien',
  'Ralph soll stoppen wenn:',
  '- Alle Tasks in @fix_plan.md erledigt sind',
  '- Tests erfolgreich laufen',
  '',
  '## Wichtige Hinweise',
  '- Der Plan traegt Prioritaeten aus einer gemeinsamen Liste',
  '---PROMPT_MD_END---',
  '',
  '---FIX_PLAN_START---',
  '# Task-Liste',
  '',
  '## Phase 1: Analyse',
  '- [ ] Anforderung aus dem Prompt klarstellen (Prioritaet: HOCH)',
  '- [ ] Betroffene Dateien bestimmen (Prioritaet: HOCH)',
  '',
  '## Phase 2: Umsetzung',
  '- [ ] Aenderung umsetzen (Prioritaet: MITTEL)',
  '- [ ] Randfaelle abdecken (Prioritaet: NIEDRIG)',
  '',
  '## Phase 3: Abschluss',
  '- [ ] Tests ergaenzen (Prioritaet: MITTEL)',
  '---FIX_PLAN_END---',
].join('\n');

process.stdout.write(JSON.stringify({ success: true, output: output }) + '\n');
process.exit(0);
