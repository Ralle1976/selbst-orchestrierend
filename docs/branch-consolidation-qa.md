# Branch-Konsolidierung & QA-Bericht

**Datum:** 2026-12-02
**Basis-Branch:** `main` (Tip `3065415`)
**Arbeits-Branch:** `fleet/job-mx6lq3ey-6ea951`
**Worktree-Status:** sauber (kein `[SKIP-DIRTY]`)

Dieser Bericht bewertet die offenen Feature-Branches, protokolliert die
Test- und Gate-Ergebnisse und schlägt eine konkrete Merge-Reihenfolge nach
`main` vor. Er führt selbst **keinen** Merge nach `main` aus.

---

## 1. Kurzfassung

| # | Befund | Schwere | Status |
|---|---|---|---|
| B-1 | Commit-Metadaten enthalten eine echte, nicht-noreply E-Mail-Adresse | **kritisch** | offen |
| B-2 | `main` ist für sein Shell-Flaggschiff `ralph_loop.sh` **nicht lauffähig** | **hoch** | Fix liegt im QA-Branch |
| B-3 | Watch-Daemon meldet Stillstand immer mit `0` Sekunden | **hoch** | offen |
| B-4 | `init`-Prompt-Vorlage verliert ~40 % Inhalt | **hoch** | offen |
| B-5 | `circuit_breaker.sh` schreibt ungültiges JSON in die History | **mittel** | offen |
| B-6 | `json_escape` maskiert `\n`/`\t`/`\r` nicht → ungültiges JSON | **mittel** | offen |
| B-7 | `main`-Checker ignoriert `--history`/`--commits` (falsches Grün) | **mittel** | im Hygiene-Branch behoben |

**Empfehlung:** QA-Branch und Hygiene-Branch beide nach `main` übernehmen.
Der QA-Branch repariert B-2 und liefert die erste echte Testsuite mit — ohne ihn
bleibt `main` funktional kaputt. Vor dem Merge müssen B-3 bis B-6 behoben und
B-1 aus der Historie entfernt werden.

**Merge-Aufwand:** Alle Kombinationen sind **konfliktfrei** (verifiziert).
Kein einziger Merge-Konflikt, in keiner Reihenfolge.

---

## 2. Branch-Inventar

| Branch | Tip | Abstand zu `main` | Tests | Hygiene-Gate |
|---|---|---|---|---|
| `main` | `3065415` | 0 / 0 | keine (`tests/` existiert nicht) | PASS (32 Dateien), aber History nicht prüfbar |
| `fleet/selbst-orchestrierend-qa-hardening` | `0b2fc5d` | +1 / −2 | 278 passed, 4 skipped | **FAIL** (2 Befunde) |
| `fleet/job-mx68z3jm-88b7ae` (remote) | `6ecd65e` | +3 / 0 | 17 passed | PASS |
| `fleet/job-mx68z3jm-88b7ae` (lokal) | `00de2e5` | +4 / 0 | 17 passed | PASS |
| `fleet/job-mx6lq3ey-6ea951` (dieser) | — | +1 / 0 | 16 passed | PASS |

Beobachtungen:

- Der QA-Branch ist **2 Commits hinter `main`** (Merge-Base `bff8d30`). Er
  kennt `CONTRIBUTING.md`, `SECURITY.md`, `ROADMAP.md`, `.github/` und
  `scripts/check_public_hygiene.py` nicht. Ein Merge nimmt sie mit, ein Rebase
  nicht — deshalb **Merge statt Rebase**.
- Der Hygiene-Branch ist ein **reiner Fast-Forward** von `main`.
- Der Hygiene-Branch hat einen **ungepushten** Commit `00de2e5`
  (`ci(hygiene): check commit metadata and run tests in CI`). Er ergänzt
  `fetch-depth: 0`, den Commit-Range-Check und eine `tests`-Job. Dieser Commit
  ist das wichtigste Einzelartefakt im Review, weil er das Tor für B-1 ist.

---

## 3. Test- und Gate-Ergebnisse

Alle Läufe offline, Python 3.11, pytest 9.0.2, ruff 0.15.10.

| Zustand | Kommando | Ergebnis |
|---|---|---|
| `main` allein | `python -m pytest` | `no tests ran` — keine Testbasis vorhanden |
| QA-Branch | `python -m pytest` | **278 passed, 4 skipped** (282) |
| Hygiene-Branch | `python -m pytest tests/` | **17 passed** |
| `main` + QA | `python -m pytest` | 278 passed, 4 skipped |
| `main` + Hygiene + QA | `python -m pytest` | **295 passed, 4 skipped** (299) |
| `main` + Hygiene + QA + dieser Branch | `python -m pytest` | **311 passed, 4 skipped** (315) |
| `main` + Hygiene + QA + dieser Branch | `python -m ruff check .` | **All checks passed!** |
| `main` allein | `python -m ruff check .` | **11 Befunde** (vorbestehend, `src/`) |
| QA-Branch | `python -m ruff check .` | All checks passed! |

`main` hat 11 ruff-Befunde in `src/` (toter Code, ungenutzte Imports, bare
`except`, `f`-Strings ohne Platzhalter). Der QA-Branch behebt alle 11 — der
Lint-Stand ist ein weiterer Grund für den Merge. Die in diesem Bericht
hinzugefügten Dateien sind lint-clean (`ruff check` auf `scripts/commit_identity.py`,
`scripts/rewrite_commit_identity.py` und `tests/` → *All checks passed!*).

Hygiene-Gate (`python scripts/check_public_hygiene.py`):

| Zustand | Ergebnis | Exit |
|---|---|---|
| `main` | PASSED, 0 findings / 32 Dateien | 0 |
| `main` + QA | PASSED, 0 findings / 58 Dateien | 0 |
| `main` + Hygiene + QA | PASSED, 0 findings / 60 Dateien | 0 |
| `main` + Hygiene + QA + dieser Branch | PASSED, 0 findings / 62 Dateien | 0 |
| QA-Branch, Commit-Range | **FAILED, 2 findings** | 1 |
| Hygiene-Branch, Commit-Range | PASSED, 0 findings / 60 Dateien, 3 Commits | 0 |

Hinweis: `main` allein meldet für `--history` „PASSED“, weil der Checker auf
`main` kein Argument-Parsing hat (B-7). Der Commit-Range-Check existiert erst
im Hygiene-Branch. Das erklärt, warum der PII-Befund auf `main` nicht
auffällt, obwohl er bereits auf `origin` liegt.

---

## 4. Details der Befunde

### B-1 — PII in Commit-Metadaten (kritisch)

Commit `0b2fc5d5c90e8e755dd554ea608567136bd7abae` (Tip des QA-Branches) trägt
als **Author- und Committer-Adresse eine echte geschäftliche E-Mail-Adresse**
einer Person, nicht die GitHub-noreply-Adresse. Der Wert wird hier bewusst
nicht wiederholt; identifizierbar ist der Commit über die SHA.

Der Commit liegt bereits auf `origin`. Das Repository ist `PUBLIC`. Damit ist
die Adresse öffentlich exponiert, und sie bleibt exponiert, auch wenn der
QA-Branch später aus `main` entfernt wird — die Historie des gelöschten
Branches bleibt im Objekt-Store des Forks erhalten.

Erkennung und Behebung sind mit dem Repo-eigenen Gate möglich:

```
python scripts/check_public_hygiene.py --commits main..fleet/selbst-orchestrierend-qa-hardening
→ FAILED: author identity of the repository owner is not a GitHub noreply address
→ FAILED: committer identity of the repository owner is not a GitHub noreply address
```

Für die Umsetzung liegt `scripts/rewrite_commit_identity.py` bei. Das Werkzeug
ist Dry-Run-Default, verschiebt **keinen** bestehenden Ref, pusht **nie** und
validiert das Ergebnis mit dem Repo-eigenen Checker, bevor es den Push-Befehl
ausgibt. Tree, Commit-Message und Zeitstempel bleiben byte-identisch; nur die
Identitätsfelder ändern sich. Verifiziert:

```
python scripts/rewrite_commit_identity.py --range main..fleet/selbst-orchestrierend-qa-hardening
→ 1 commit(s), 1 need rewriting
→ Dry run. Re-run with --apply to create the rewritten commits.

python scripts/rewrite_commit_identity.py --range main..fleet/selbst-orchestrierend-qa-hardening --apply
→ Rewritten history written to refs/rewritten/selbst-orchestrierend-qa-hardening
→ Hygiene check PASSED: 0 findings across 62 file(s) and 1 commit(s).
```

Der Fix ändert den Commit-SHA. Das ist unvermeidbar und auch der Punkt:
nur so verschwindet die Adresse aus der Historie.

### B-2 — `main` ist für `ralph_loop.sh` nicht lauffähig (hoch)

`ralph-system/ralph_loop.sh` sourct unter `set -e` zwei Dateien aus
`ralph-system/lib/`. Dieses Verzeichnis existiert auf `main` nicht:

```
$ bash ralph-system/ralph_loop.sh --help
ralph-system/ralph_loop.sh: line 10: ralph-system/lib/response_analyzer.sh: No such file or directory
exit code = 1
```

Der QA-Branch legt `ralph-system/lib/{response_analyzer,circuit_breaker}.sh` an
und macht die Hauptfunktion damit überhaupt erst startbar. Das ist der stärkste
Grund für den Merge.

### B-3 — Watch-Daemon meldet Stillstand immer mit `0` Sekunden (hoch)

In `src/orchestrator_watch.py` setzt `observe()` die Zeitmarke zurück, *bevor*
der Aufrufer die Stillstandsdauer abliest:

```
src/orchestrator_watch.py:68    self.last_change_time = now
src/orchestrator_watch.py:303   print(f"... Stillstand erkannt ({int(state.stalled_for(clock()))}s)")
src/orchestrator_watch.py:305   intervene_stall(state.stalled_for(clock()))
```

`stalled_for()` ist `now - last_change_time` und damit direkt nach `observe()`
immer `0`. Folge: das Log meldet „Stillstand erkannt (0s)“ und der
LLM-Hint sagt „Ralph scheint seit 0 Sekunden festzustecken“ — die zentrale
Information des Daemons geht verloren. Ein Test deckt das nicht ab, weil
`tests/test_orchestrator_watch.py` nur prüft, dass die Hint-Datei existiert.

Fix: die Dauer vor dem Zurücksetzen abgreifen (z. B. `observe()` den Wert
zurückgeben lassen) und einen Regressionstest ergänzen, der die an
`intervene_stall` übergebene Dauer auf `> 0` prüft.

### B-4 — `init`-Prompt-Vorlage verliert ~40 % Inhalt (hoch)

Die Vorlage in `src/orchestrator_prompts.py` enthält gegenüber `main` nur noch
eine statt drei Phasen und verzichtet auf mehrere Abschnitte:

| Element | `main` | QA-Branch |
|---|---|---|
| `## Phase 1..3` | 3 Phasen | 1 Phase |
| `[Anforderung 2]`, `[Vorgabe 2]` | vorhanden | fehlen |
| `[Weitere Kriterien]` | vorhanden | fehlt |
| `## Wichtige Hinweise` | vorhanden | fehlt |
| „Integriere das bisherige Wissen in die PROMPT.md“ | vorhanden | fehlt |

Der LLM wird damit angewiesen, flachere Pläne zu erzeugen. `init` ist der
Haupteinstieg des Werkzeugs. Der Fix ist ein Zurückkopieren der alten Vorlage
ohne Verhaltensrisiko.

### B-5 — `circuit_breaker.sh` schreibt ungültiges JSON (mittel)

```
ralph-system/lib/circuit_breaker.sh:55-57
    for value in "$files_changed" "$output_length"; do
        [[ "$value" =~ ^[0-9]+$ ]] || value=0
    done
```

Die Schleife bindet nur die Schleifenvariable `value`; `files_changed` und
`output_length` des Aufrufers bleiben unverändert. Nicht-numerische Werte
landen unquoted im JSON und machen die History-Datei unlesbar. Zusätzlich
koerziert die Bash-Arithmetik `"abc"` stillschweigend zu `0`, was
„kein Fortschritt“ vortäuscht und den Circuit Breaker zu früh auslösen lässt.

Fix: je Wert einzeln prüfen und in die Aufrufervariable zurückschreiben.

### B-6 — `json_escape` maskiert `\n`, `\t`, `\r` nicht (mittel)

```
ralph-system/ralph_loop.sh:169
    printf '%s' "$1" | tr -d '\000-\010\013\014\016-\037' | sed 's/\\/\\\\/g; s/"/\\"/g'
```

`tr` löscht 0–8, 11, 12 und 14–31, lässt aber 9 (Tab), 10 (Newline) und 13
(CR) stehen. Ein Newline im Output-Tail erzeugt damit einen wörtlichen
Zeilenumbruch innerhalb eines JSON-Strings — `status.json` und
`progress.json` werden unparsbar, und genau diese Datei liest der Monitor.

Fix: `\n`, `\t`, `\r` in der `tr`-/`sed`-Kette mitbehandeln.

### B-7 — `main`-Checker ignoriert `--history`/`--commits` (mittel)

`scripts/check_public_hygiene.py` auf `main` hat kein Argument-Parsing
(`def main() -> int:` ohne `argv`). Ein Aufruf mit `--history` liefert
„PASSED“ und Exit 0, ohne dass die Historie geprüft wurde — ein falsches
Grün. Der Hygiene-Branch bringt `parse_args()` mit `--commits` und
`--history` mit; der Merge in Schritt 2 behebt diesen Punkt automatisch.

---

## 5. Merge-Vorschlag

Reihenfolge ist bindend: Schritt 1 beseitigt einen Befund, der sonst in
`main` landet; Schritt 2 stellt das Gate her, das Schritt 1 absichert; Schritt
3 nimmt den Reparatur-Branch mit.

### Schritt 1 — B-3 bis B-6 auf dem QA-Branch beheben

B-3, B-4, B-5 und B-6 sind echte Regressionen gegenüber `main` und gehören
**vor** dem Merge. Sie sind unabhängig voneinander behebbar. Danach:

```
python -m pytest                    # erwartet: 278 passed, 4 skipped
python -m ruff check .              # erwartet: All checks passed!
```

### Schritt 2 — PII aus der Historie des QA-Branches entfernen

```
python scripts/rewrite_commit_identity.py \
    --range main..fleet/selbst-orchestrierend-qa-hardening
# Review der Ausgabe, dann:
python scripts/rewrite_commit_identity.py \
    --range main..fleet/selbst-orchestrierend-qa-hardening --apply
git push --force-with-lease origin \
    refs/rewritten/selbst-orchestrierend-qa-hardening:refs/heads/fleet/selbst-orchestrierend-qa-hardening
```

Der Push ist ein Force-Push auf einen geteilten Branch und braucht eine
explizite Freigabe. Nach dem Push muss der Branch erneut gegen das Gate
geprüft werden:

```
python scripts/check_public_hygiene.py --commits main..fleet/selbst-orchestrierend-qa-hardening
→ erwartet: PASSED, Exit 0
```

### Schritt 3 — Hygiene-Branch pushen und nach `main` fast-forwarden

Der Commit `00de2e5` (CI-Gate: `fetch-depth: 0`, Commit-Range-Check,
`tests`-Job) ist bisher nur lokal. Er ist der wichtigste einzelne Commit im
gesamten Review, weil er B-1 künftig automatisch aufdeckt.

```
git push origin fleet/job-mx68z3jm-88b7ae
git checkout main
git merge --ff-only fleet/job-mx68z3jm-88b7ae
```

Ergebnis: `main` trägt jetzt einen Checker mit `--commits`/`--history` und
eine CI, die den gepushten Commit-Range prüft und die Tests fährt.

### Schritt 4 — QA-Branch nach `main` mergen

Der QA-Branch liegt 2 Commits hinter `main`; ein Fast-Forward ist deshalb
nicht möglich. Ein Merge ist es sehr wohl — verifiziert konfliktfrei in allen
Kombinationen, inklusive Dreifach-Merge.

```
git checkout main
git merge --no-ff fleet/selbst-orchestrierend-qa-hardening
```

Ein **Merge statt Rebase** ist hier richtig: so behält `main` die Dateien
`CONTRIBUTING.md`, `SECURITY.md`, `ROADMAP.md`, `.github/` und
`scripts/check_public_hygiene.py`, ohne dass sie in einem Rebase-Konflikt
neu angelegt werden müssten.

### Schritt 5 — Gates nach dem Merge

```
python -m pytest                              # erwartet: 295 passed, 4 skipped
python -m ruff check .                        # erwartet: All checks passed!
python scripts/check_public_hygiene.py        # erwartet: PASSED, 0 findings
python scripts/check_public_hygiene.py --history
bash ralph-system/ralph_loop.sh --help        # erwartet: Exit 0 (B-2 behoben)
```

---

## 6. Weitere Beobachtungen ohne Merge-Blockade

Aus dem Code-Review, nach Schwere sortiert. Keiner dieser Punkte blockiert den
Merge, alle sollten als Follow-up erfasst werden.

| Schwere | Befund | Ort |
|---|---|---|
| mittel | `replan` verwirft gültige Pläne ohne Checkboxen stillschweigend | `src/orchestrator_service.py`, `src/orchestrator_plan.py` |
| mittel | Task-Zählung geändert: `- [x]` ohne Text wird nicht mehr gezählt, Prosa-`[ ]` ignoriert → Zahlen in `analyze`/`summary`/`next` verschieben sich | `src/orchestrator_plan.py` |
| mittel | `subprocess.run(text=True)` ohne `encoding=` → nicht-UTF-8-Locale bricht Emoji-Prompts, Fehler wird als „Could not start CLI“ gemaskt | `src/orchestrator_cli_client.py` |
| mittel | Exception-Handling in beiden Daemons von `Exception` auf `(OSError, ValueError)` verengt → unerwartete Fehler killen den Daemon | `src/orchestrator_watch.py`, `src/multi_provider_consolidator.py` |
| mittel | `append_jsonl` hat keinen Symlink-Guard, `atomic_write_text` schon → asymmetrisch | `src/orchestrator_io.py` |
| mittel-niedrig | `_write_state_file` re-raiset → Traceback statt sauberem Exit-Code | `src/orchestrator_service.py` |
| mittel-niedrig | `EXIT_SIGNALS_FILE`-Override ist tot, wird nach dem Sourcing überschrieben | `ralph-system/ralph_loop.sh`, `ralph-system/lib/response_analyzer.sh` |
| mittel-niedrig | `elapsed_seconds` fest auf `* 10` verdrahtet, obwohl das Poll-Intervall konfigurierbar ist | `ralph-system/ralph_loop.sh` |
| mittel-niedrig | `stop_daemon` akzeptiert unter Windows jede PID → kann fremde Prozesse beenden | `src/orchestrator_watch.py` |
| mittel-niedrig | `setup.sh` verlangt installierte Templates; `install.sh` trägt `$RALPH_BIN_DIR` nicht in den `PATH`, `ralph-import` braucht es aber | `ralph-system/setup.sh`, `ralph-system/install.sh` |
| mittel-niedrig | GNU-only `timeout`/`date -d`/`sed -i` brechen unter macOS; die Testsuite selbst hängt an GNU `timeout` | `ralph-system/ralph_loop.sh`, `tests/test_shell_scripts.py` |
| niedrig | Öffentliche API des alten Monolithen vollständig entfernt, nicht re-exportiert → externe Importer brechen (repo-intern keine Auswirkung) | `src/gemini_orchestrator.py` |
| niedrig | `*.bak` fehlt in `.gitignore` → `@fix_plan.md.bak` landet in Ralph-Projekten | `.gitignore`, `src/orchestrator_service.py` |
| niedrig | Toter Code, der nur von Tests verwendet wird (`resolve_inside`, `missing_tasks`, `node_available`, …) | diverse |
| niedrig | `filterwarnings` in `pyproject.toml` ersetzt die pytest-Defaults statt sie zu ergänzen | `pyproject.toml` |
| niedrig | `watch --status` ist nur in `docs/orchestrate.md` dokumentiert, nicht im README | `README.md` |
| niedrig | `ralph_import.sh` schreibt Fehler nach stdout, die anderen Skripte nach stderr | `ralph-system/ralph_import.sh` |

Ein Teil der Punkte ist Testschärfe, nicht Produktfehler: mehrere Tests im
QA-Branch würden auch mit kaputter Implementierung grün bleiben (z. B. prüft
der Stall-Test nur, dass die Hint-Datei existiert, nicht die übergebene Dauer).

---

## 7. Reproduktion

```bash
python -m pytest
python -m ruff check .
python scripts/check_public_hygiene.py
python scripts/check_public_hygiene.py --commits main..fleet/selbst-orchestrierend-qa-hardening
python scripts/rewrite_commit_identity.py --range main..fleet/selbst-orchestrierend-qa-hardening
```

Merge-Konflikte wurden in Wegwerf-Worktrees geprüft, nicht in `main`:

| Kombination | Konflikte |
|---|---|
| `main` + QA | keine |
| `main` + Hygiene | keine (Fast-Forward) |
| `main` + Hygiene + QA | keine |
