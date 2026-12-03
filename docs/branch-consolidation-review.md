# Branch-Konsolidierung: Review und Merge-Vorschlag

Gegenstand: Konsolidierung der offenen Feature-Branches nach `main`.
Basis: `origin/main` @ `3065415`.
Methode: alle Befunde wurden nachgemessen (Messwerte, siehe
[Prüfprotokoll](#prüfprotokoll)); übernommen wurde kein Befund aus den
vorhandenen QA-Dokumenten ohne eigenen Nachweis.

Dieses Dokument beschreibt **keinen** ausgeführten Merge. Es ist ein
Vorschlag. Der Merge selbst, das Umschreiben der Historie und jeder Push
nach `main` sind Maintainer-Entscheidungen.

---

## 1. Kurzfassung

Alle vier offenen Branches sind inhaltlich gut und **ohne Konflikt
miteinander kombinierbar**. Der vollständige Merge-Zustand besteht die
Testsuite mit **311 Tests, 4 übersprungenen, 0 Fehlern**.

Der Merge ist trotzdem **noch nicht freigegeben**. Drei Klassen von
Befunden blockieren:

| # | Klasse | Schwere | Betroffene Branches |
|---|---|---|---|
| B-1 | Nicht-noreply-Identität in der Commit-Historie | kritisch | `fleet/selbst-orchestrierend-qa-hardening` |
| B-2 | `Co-Authored-By:`-Trailer bricht das eigene CI-Gate | hoch | `fleet/job-mx6lq3ey-6ea951` |
| B-3 | Identity-Rewrite löscht 9 Dateien **stillschweigend** | kritisch | Werkzeug auf `fleet/job-mx6lq3ey-6ea951` |
| N-1 | Drei Shell-Skripte ohne Ausführungsbit | mittel | alle betroffenen Branches |
| B-7 | `main` prüft Commit-Ranges gar nicht | hoch | `main` selbst |

B-3 ist der wichtigste Befund dieses Reviews: Das in
`docs/branch-consolidation-qa.md` dokumentierte und dort als *verifiziert*
ausgewiesene Reparaturkommando **zerstört den Inhalt des Repositories** und
meldet dabei „PASSED". Details in [Abschnitt 4](#4-der-kritische-fall).

Zusätzlich enthält der QA-Hardening-Branch drei echte Produktfehler, die
beim Merge in `main` landen würden (B-4, B-5/C-6, C-1). Sie sind in
[Abschnitt 5](#5-produktfehler-im-qa-hardening-branch) beschrieben.

---

## 2. Branch-Inventar

| Branch | Commits über `origin/main` | Merge-Base | Merge-Typ | Inhalt |
|---|---|---|---|---|
| `fleet/job-mx68z3jm-88b7ae` | 4 | `3065415` | Fast-Forward | range-fähiger Hygiene-Checker, `hygiene_history.py`, Exec-Bits, 17 Tests |
| `fleet/job-mx6lq3ey-6ea951` | 1 | `3065415` | Fast-Forward | Identity-Rewrite-Werkzeug, 16 Tests, QA-Dokument |
| `fleet/job-mx6uwh4y-2500b1` | 4 | `3065415` | Fast-Forward | Konsolidierungs-Plan (nur Doku) |
| `fleet/selbst-orchestrierend-qa-hardening` | 1 (+2 zurück) | `bff8d30` | 3-Wege | Orchestrator-Refactor, 278 Tests, neue `ralph-system/lib/` |

Zwei Punkte, die in den vorhandenen Dokumenten unterschiedlich dargestellt
sind und hier nachgemessen wurden:

- **Fast-Forward ist möglich** – für die ersten drei Branches. Sie sind
  Geschwister, alle drei basieren direkt auf `3065415`. Deshalb ist *nach
  dem ersten* Merge kein weiterer `--ff-only` möglich; Branches 2 und 3
  brauchen `--no-ff`.
- **`fleet/job-mx6uwh4y-2500b1` ist ein Merge-Teilnehmer**, der in keinem
  der beiden vorhandenen Merge-Verfahren vorkommt. Er ist ein reiner
  Doku-Branch und kollidiert mit nichts.

`main` ist lokal **2 Commits hinter** `origin/main`. Alle folgenden
Kommandos setzen deshalb auf `origin/main` auf.

---

## 3. Messergebnisse

Ausgeführt in isolierten Worktrees, damit kein Branch bewegt wurde:

| Zustand | pytest | Hygiene-Check | Ergebnis |
|---|---|---|---|
| `main` (`3065415`) | **keine Tests vorhanden** | PASSED, 0 findings / 32 Dateien | Ausgangslage |
| `fleet/job-mx68z3jm-88b7ae` | 17 passed | PASSED, 0 findings / 34 Dateien | ok |
| `fleet/job-mx6lq3ey-6ea951` | 16 passed | PASSED, 0 findings / 36 Dateien | ok |
| `fleet/job-mx6uwh4y-2500b1` | keine Tests (reiner Doku-Branch) | PASSED, 0 findings / 33 Dateien | ok |
| `fleet/selbst-orchestrierend-qa-hardening` | 278 passed, 4 skipped | PASSED, 0 findings / 53 Dateien | ok |
| **alle vier kombiniert** | **311 passed, 4 skipped** | PASSED, 0 findings | **0 Merge-Konflikte** |
| zusätzlich dieses Branch (Gate-Tests) | 323 passed, 4 skipped | PASSED, 0 findings / 35 Dateien | ok |

Die 4 Übersprungenen Tests sind Symlink-Tests (`symlinks not permitted on
this platform`) und damit plattformbedingt, kein Fehler.

**`main` hat keine Tests.** Die gesamte Testabdeckung existiert nur auf den
Branches. Ein Merge nach `main` ist deshalb die Voraussetzung dafür, dass
überhaupt eine Testbasis existiert – und zugleich der Moment, in dem ein
Fehler in `main` landen kann.

---

## 4. Der kritische Fall

### 4.1 Was passiert

`scripts/rewrite_commit_identity.py` soll eine nicht-noreply Identität aus
der Historie entfernen. Das Werkzeug setzt dabei den neuen Parent auf die
Range-Basis und übernimmt den **Original-Baum** des Commits:

`scripts/commit_identity.py`, `rewrite_range()`:

```python
parent = base                      # neue Basis wird zum Parent
...
new_sha = rewrite_commit(root, commit, new_parent, name, email)
```

`rewrite_commit()` ruft `git commit-tree` mit dem unveränderten Original-Baum
auf. Der neue Commit bekommt also den Baum des alten, aber den Parent der
Range-Basis.

Solange die Range-Basis der echte Parent des Commits ist, ist das korrekt.
Ist die Basis eine **spätere** Commit als der echte Parent, kehrt der
umgeschriebene Commit alles um, was zwischen Parent und Basis hinzugekommen
ist – und der Merge löscht diese Dateien, **ohne Konflikt**.

### 4.2 Nachweis

Das in `docs/branch-consolidation-qa.md:129` und `:254` dokumentierte und
dort als verifiziert ausgewiesene Kommando ist:

```
python scripts/rewrite_commit_identity.py --range main..fleet/selbst-orchestrierend-qa-hardening --apply
```

Ausgeführt in einem Wegwerf-Klon gegen `main` @ `3065415`:

```
Rewritten history written to refs/rewritten/selbst-orchestrierend-qa-hardening
Hygiene check: Hygiene check PASSED: 0 findings across 36 file(s).
```

Der neue Commit: Parent `3065415`, Baum `0416c1a`.

Der anschließende Merge nach `main` erzeugt **0 Konflikte** und löscht
**9 Dateien**:

```
.github/CODEOWNERS
.github/ISSUE_TEMPLATE/bug_report.md
.github/ISSUE_TEMPLATE/feature_request.md
.github/pull_request_template.md
.github/workflows/hygiene.yml      <- das CI-Gate selbst
CONTRIBUTING.md
ROADMAP.md
SECURITY.md
scripts/check_public_hygiene.py   <- der Checker selbst
```

Der Löschvorgang ist für den Aufrufer unsichtbar: kein Konflikt, Exit-Code 0,
„PASSED". Das Werkzeug prüft nur Identitäten und Dateiinhalte auf Lecks,
**niemals**, ob der Bauminhalt erhalten blieb.

### 4.3 Korrektur

Die Range-Basis muss der Merge-Base entsprechen, nicht `main`:

```
BASE=$(git merge-base origin/main fleet/selbst-orchestrierend-qa-hardening)
python scripts/rewrite_commit_identity.py --range "$BASE..fleet/selbst-orchestrierend-qa-hardening" --apply
```

Nachgemessen: Parent `bff8d30`, derselbe Baum `0416c1a`, Merge nach `main`
mit **0 Konflikten** und **0 verlorenen Dateien**.

`git merge-base` ist der robusten Form; ein fest verdrahtetes Commit-SHA
wird falsch, sobald `main` weiterläuft.

### 4.4 Empfehlung

1. Die Korrektur aus 4.3 anwenden, **bevor** der Branch gemergt wird.
2. Den umgeschriebenen Branch nur per `--force-with-lease` pushen; der alte
   Commit bleibt über die Remote-Tracking-Refs erreichbar, solange nicht
   gepusht wurde.
3. Das Werkzeug um eine Inhaltserhaltungs-Prüfung ergänzen, oder – wie hier
   geschehen – das Gate aus [Abschnitt 6](#6-gate) als externe Prüfung
   nutzen. Ein Test, der einen divergierten Base verwendet, fehlt: alle
   vorhandenen Tests rufen `rewrite_range()` mit leerer Basis auf.

---

## 5. Produktfehler im QA-Hardening-Branch

Diese Fehler sind keine Konsolidierungsprobleme, sie landen aber mit dem
Merge in `main`. Alle Angaben sind nachgemessen.

| ID | Schwere | Fundstelle | Beschreibung |
|---|---|---|---|
| B-4 | hoch | `src/orchestrator_prompts.py` | Die Prompt-Vorlage verliert gegenüber `main` fast 40 % des Inhalts: 3 Phasen → 1, 2 Anforderungen → 1, 2 Vorgaben → 1, `[Weitere Kriterien]` und `## Wichtige Hinweise` entfallen vollständig. |
| B-5 / C-6 | mittel | `ralph-system/lib/circuit_breaker.sh:55-57` | Die Zahlen-Bereinigung ist ein No-op: der Schleifenwert `value` wird sanitisiert, die Variablen `files_changed` und `output_length` behalten aber ihren nicht-numerischen Wert. Nicht-numerische Werte landen unquoted im JSON. |
| B-6 | mittel | `ralph-system/ralph_loop.sh:169` | `json_escape` entfernt Steuerzeichen 0–8, 11, 12, 14–31, lässt aber TAB (9), LF (10) und CR (13) stehen. Diese landen roh in JSON-Strings. Nachgemessen: die Funktion erzeugt für alle drei Zeichen **ungültiges JSON** (`Invalid control character`); Backslash und Anführungszeichen werden korrekt escaped. |
| C-1 | hoch | `src/orchestrator_service.py:265-296` | `add_task()` schreibt den Aufgabentext **ungeredacted** in `@fix_plan.md`, in die `.bak`-Sicherung, in `events.jsonl` und auf stdout. `io_utils.redact_secrets` existiert, wird aber nur von `memory_interface.py:54` und von `short()` genutzt – die Schreib- und Emit-Pfade von `add_task` umgehen es vollständig. Der Task-Text geht danach verbatim in sechs Prompt-Funktionen an das LLM. |
| C-2 | hoch | `src/memory_interface.py:46-58` | Unbewachter Read-Modify-Write auf `knowledge.json` (und `summaries.json`, `provider_status.json`). Bei 10 parallelen Schreibern gehen 5 der 10 Keys verloren. |
| N-1 | mittel | `ralph-system/install.sh`, `ralph-system/lib/*.sh` | Drei Skripte werden als Modus `100644` committet. `README.md` dokumentiert `./install.sh` → Permission denied. Der Exec-Bit-Fix auf `fleet/job-mx68z3jm-88b7ae` repariert die Klasse, aber `install.sh` existiert auf diesem Branch noch nicht – im gemergten Zustand bleibt es kaputt. |

N-1 ist die einzige Beobachtung, die kein Test fängt: `tests/test_shell_scripts.py`
ruft die Skripte über `run_bash()` auf und prüft das Ausführungsbit nie.

---

## 6. Gate

`scripts/verify_consolidation.py` prüft einen Merge-Zustand, ohne einen Ref
zu bewegen. Es ergänzt den repo-eigenen Checker um genau die Prüfungen, die
dieser nicht abdeckt.

```
python scripts/verify_consolidation.py --base origin/main --candidate <ref>
```

| Check | Prüft |
|---|---|
| `tree-conservation` | Der Merge verliert keine Datei aus der Basis. Berechnet über `git merge-tree --write-tree`, verändert also keinen Ref. |
| `exec-bit` | Jedes versionierte `*.sh` trägt Modus `100755`. |
| `identity` | Alle hinzugefügten Commits nutzen eine GitHub-noreply-Identität. Gibt nur die Klassifikation aus, nie die Adresse. |
| `trailers` | Kein `Co-Authored-By:`-Trailer in den hinzugefügten Commits. |
| `hygiene` | Der repo-eigene Checker besteht den Commit-Range. |
| `rewrite-delta` | Eine umgeschriebene Historie ändert genau dieselben Pfade wie das Original. |

`rewrite-delta` schließt die Lücke aus [4.4](#44-empfehlung) von außen:

```
python scripts/verify_consolidation.py --base origin/main --candidate <ref> \
    --original-range  <base>..<head> --rewritten-range <base>..<head>
```

Der Check `hygiene` weist ausdrücklich darauf hin, wenn der Checker den
Rangeparameter ignoriert – auf `main` ist das der Fall (B-7), wodurch der
eigene Checker dort ein falsches Grün liefert.

---

## 7. Merge-Vorschlag

```bash
# 0. Basis aktualisieren. Lokales main ist 2 Commits hinter origin/main.
git fetch origin
git checkout main
git reset --hard origin/main

# 1. Lokale Identität auf die GitHub-noreply-Adresse des Repo-Owners setzen
#    (nicht die globale Arbeits-Identität), sonst erbt der Merge-Commit sie
#    und erzeugt selbst ein Leak. Den aktuellen Wert zeigt:
git config user.email
git config user.name  "Ralle1976"
git config user.email "<github-noreply-address>"

# 2. Hygiene-Branch: range-fähiger Checker, Exec-Bits, Tests.
git merge --ff-only fleet/job-mx68z3jm-88b7ae

# 3. QA-Branch: Co-Authored-By-Trailer entfernen (B-2), Signed-off-by bleibt.
#    Danach mergen.
git merge --no-ff fleet/job-mx6lq3ey-6ea951

# 4. Doku-Branch.
git merge --no-ff fleet/job-mx6uwh4y-2500b1

# 5. Identity-Rewrite für den QA-Hardening-Branch – mit der MERGE-BASE,
#    nicht mit main (siehe Abschnitt 4).
BASE=$(git merge-base origin/main fleet/selbst-orchestrierend-qa-hardening)
python scripts/rewrite_commit_identity.py \
    --range "$BASE..fleet/selbst-orchestrierend-qa-hardening" --apply
git push --force-with-lease origin \
    refs/rewritten/selbst-orchestrierend-qa-hardening:refs/heads/fleet/selbst-orchestrierend-qa-hardening

# 6. QA-Hardening-Branch mergen.
git merge --no-ff fleet/selbst-orchestrierend-qa-hardening

# 7. Exec-Bits für die drei neuen Skripte (N-1).
git update-index --chmod=+x ralph-system/install.sh
git update-index --chmod=+x ralph-system/lib/circuit_breaker.sh
git update-index --chmod=+x ralph-system/lib/response_analyzer.sh
git commit -m "fix: set executable bit on ralph-system scripts"

# 8. Gate.
python scripts/verify_consolidation.py --base origin/main --candidate HEAD
python -m pytest tests/ -q
```

Schritt 2 ist der einzige Fast-Forward. Schritte 3 und 4 brauchen `--no-ff`,
weil die Branches Geschwister sind.

Reihenfolge der Schritte 3 und 4 ist austauschbar, der Schritt 5 ist es
nicht: der Rewrite muss vor dem Merge des QA-Hardening-Branches erfolgen.

---

## 8. Offene Entscheidungen für den Maintainer

1. **Force-Push** (Schritt 5) auf einen geteilten Branch. Braucht eine
   ausdrückliche Freigabe – der Job, auf dem dieser Vorschlag entstanden ist,
   führt ihn bewusst nicht aus.
2. **Token-Scope**: das lokal konfigurierte GitHub-Credential hat keinen
   `workflow`-Scope. Pushes, die `.github/workflows/` ändern, werden von
   GitHub abgelehnt. Betrifft Schritt 2, wenn der Hygiene-Workflow dort
   angepasst wird. Alternative: Merge per Pull Request.
3. **B-4, B-5/C-6, B-6, C-1, C-2** (Abschnitt 5): beheben vor dem Merge oder
   als eigenen Folge-Branch nachziehen. Der Vorschlag in Abschnitt 7 nimmt
   sie mit in `main`.
4. **`install.sh`-Exec-Bit** (N-1) gehört in denselben Fix wie die beiden
   `lib/*.sh`, sonst bleibt eine Klasse von Defekten bestehen.

---

## Prüfprotokoll

Ausgeführt in isolierten Worktrees bzw. einem Wegwerf-Klon; das Repository,
seine Branches und alle Refs wurden dabei unverändert gelassen.

| # | Prüfung | Ergebnis |
|---|---|---|
| 1 | pytest je Branch, isolierte Worktrees | 17 / 16 / – / 278+4 |
| 2 | pytest im vollständigen Merge-Zustand | 311 passed, 4 skipped |
| 3 | `git merge-tree` über alle vier Branches | 0 Konflikte, 65 Dateien, 0 verloren |
| 4 | Rewrite mit Basis `main` | 9 Dateien gelöscht, 0 Konflikte, „PASSED" |
| 5 | Rewrite mit Basis = Merge-Base | 0 Dateien gelöscht, 0 Konflikte, PASSED |
| 6 | `rewrite-delta` gegen beide Rewrite-Ergebnisse | 9 abweichende Pfade vs. 37 identische |
| 7 | Exec-Bits im gemergten Zustand | 3 von 8 Skripten ohne Ausführungsbit |
| 8 | Hygiene-Range-Check im gemergten Zustand | 3 findings (Identität, Trailer) |
| 9 | `json_escape` gegen `json.loads` | ungültig für TAB, LF, CR |
| 10 | Prompt-Vorlage gemergt vs. `main` | 3→1 Phasen, 2→1 Anforderungen, 2→1 Vorgaben |
| 11 | `redact_secrets`-Aufrufstellen | nur `memory_interface.py` und `short()` |
| 12 | `main`-Checker auf `--commits` | Argument wird ignoriert, falsches Grün |
