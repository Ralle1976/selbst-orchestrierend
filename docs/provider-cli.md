# Provider CLI contract

The orchestrator does not talk to an AI provider directly. It starts a small
program in `ORCHESTRATOR_CLI_DIR` (default: `~/.claude/commands`) and exchanges
JSON with it. This document describes that exchange and how to provide the
programs.

## Why this exists

The orchestrator must work with several providers (Gemini, Qwen, Kimi) that
ship different command line clients with different flags. The wrapper program
is the adapter: the orchestrator only ever speaks the contract below, and each
provider's CLI quirks stay inside the wrapper.

## The contract

**The orchestrator calls:**

```
node <ORCHESTRATOR_CLI_DIR>/<provider>-cli
```

with a JSON object on stdin:

```json
{"prompt": "<the full instruction text>", "model": "<model id>", "yolo": true}
```

| Field | Type | Meaning |
|---|---|---|
| `prompt` | string, required | The instruction the orchestrator wants answered. |
| `model` | string | Model id, passed through to the provider. |
| `yolo` | boolean | Optional. The orchestrator sets it to `true`; the wrapper may map it to the provider's "no confirmation" flag. |
| `approval_mode` | string | Optional. The consolidator sends `"yolo"` for the fallback providers. |

**The wrapper answers** with a single line of JSON on stdout and exit code 0:

```json
{"success": true, "output": "<the answer as plain text>"}
```

Rules that matter:

- The response must be **one line**. The orchestrator parses the output line by
  line, so a pretty-printed JSON object is not accepted.
- `output` must be a **string**. A number, an object or a missing key is
  treated as "no answer".
- `{"success": false, ...}` is treated as a failed call. A missing `success`
  key counts as success.
- On failure the wrapper should print a readable message on stderr and exit
  with a non-zero status. The orchestrator then reports that message.

## Where the files go

| File | Provider |
|---|---|
| `<dir>/gemini-cli` | Gemini (primary) |
| `<dir>/qwen-cli` | Qwen (fallback) |
| `<dir>/kimi-cli` | Kimi (emergency fallback) |

The directory is `ORCHESTRATOR_CLI_DIR` if that variable is set, otherwise
`~/.claude/commands`.

## Installing the shipped wrapper

The repository ships a ready-to-use wrapper:

```bash
python3 provider-clis/install.py
python3 provider-clis/install.py --dir /pfad/woanders --force
```

It copies one file under the three provider names. The wrapper derives the
provider from its own filename, so the same file serves all three, and it
calls the matching command line client (`gemini`, `qwen`, `kimi`) with the
prompt.

The wrapper expects the provider CLI itself to be installed and authenticated
separately, for example:

```bash
gemini auth login
```

## Checking the installation

```bash
orchestrate doctor
```

reports whether Node.js, the provider wrapper, the memory directory and the
optional extras (Claude Code CLI, tmux, jq) are present, and prints the
remedy for everything that is missing.

## Writing your own wrapper

Any program that honours the contract works. A minimal example in Python:

```python
#!/usr/bin/env python3
import json, subprocess, sys

request = json.loads(sys.stdin.read() or "{}")
result = subprocess.run(
    ["gemini", "--model", request.get("model", "gemini-2.0-flash"), "-p", request["prompt"]],
    capture_output=True, text=True, timeout=170,
)
if result.returncode != 0:
    sys.stderr.write(result.stderr)
    sys.exit(1)
print(json.dumps({"success": True, "output": result.stdout.strip()}))
```

Point the orchestrator at a different directory with `ORCHESTRATOR_CLI_DIR`.

## Provider fallback

The orchestrator commands (`init`, `analyze`, `replan`, `stuck`, `summary`)
always use the **Gemini** wrapper. They do not fall back to Qwen or Kimi.

The automatic fallback is implemented in the memory consolidator only, which
tries the providers in priority order (`gemini`, then `qwen`, then `kimi`) and
uses the first one that succeeds.
