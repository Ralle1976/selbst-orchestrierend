# Roadmap

## Current Scope

- Multi-agent orchestration prototype combining Python orchestrator modules (`src/`) with the Bash-based Ralph development loop (`ralph-system/`)
- Project wizard, multi-provider consolidator, and memory interface components
- Bilingual English/German documentation (`README.md`, `docs/`, `examples/`)

## Near-Term Priorities

- Keep Python orchestrator modules and `ralph-system/` Bash scripts aligned with current CLI versions
- Improve preflight validation for required environment variables and external CLI tools
- Maintain consistency between English and German documentation sections

## Maintenance & Quality

- Automated zero-leak repository hygiene checks in CI
- Focused, reproducible bug fixes and script hardening

## Non-Goals

- Operating a hosted SaaS orchestration backend
- Storing machine-specific paths or credentials in repository templates
