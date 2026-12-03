# Contributing to selbst-orchestrierend

Contributions are welcome when kept focused, verifiable, and clean.

## Workflow

1. **One issue = one small PR:** Open or reference an existing issue before starting larger changes, and keep each pull request focused on a single topic.
2. **Fork and branch:** Create a topic branch from the default branch.
3. **Sign off commits (DCO):** Every commit must include a Developer Certificate of Origin sign-off:
   ```bash
   git commit -s -m "fix: concise description"
   ```
4. **Keep private data out of the history:** Author, committer and `Signed-off-by` identities are public. Use your GitHub noreply address (`<id>+<login>@users.noreply.github.com`) instead of a private email; the hygiene check rejects commits by the repository owner that do not.
5. **Verify before opening a PR:**
   - Include reproduction steps or test verification for bug fixes and new behavior.
   - Follow the existing code style and formatting in the touched files.
   - Run the test suite and the linter; both must be green. CI runs the same commands, and the hygiene check must report `0 findings`:
     ```bash
     pip install -r requirements-dev.txt
     python -m pytest
     python -m ruff check .
     python scripts/check_public_hygiene.py --commits origin/main..HEAD
     ```
   - Audit every commit and file reachable from any ref before merging a branch that was created on another machine:
     ```bash
     git fetch origin
     python scripts/check_public_hygiene.py --history
     ```

## Review Gate

All pull requests require maintainer review (`@Ralle1976`) and passing CI checks (test suite, lint, hygiene) before merge.
