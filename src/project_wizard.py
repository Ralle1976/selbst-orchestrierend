#!/usr/bin/env python3
"""
Project Wizard - Interactive Project Setup Generator

Creates optimized PROMPT.md and @fix_plan.md based on user requirements.
Can be used standalone or called by Claude Code.

Usage:
    python3 project_wizard.py interactive    # Full interactive mode
    python3 project_wizard.py quick "desc"   # Quick setup from description
    python3 project_wizard.py templates      # Show available templates
"""

import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List

import orchestrator_io as io_utils
from orchestrator_config import MAX_PLAN_BYTES, MAX_PROMPT_BYTES
from orchestrator_templates import SCOPES, TECH_RECOMMENDATIONS, TEMPLATES


def print_banner():
    """Print wizard banner."""
    print("""
╔═══════════════════════════════════════════════════════════╗
║         🧙 Project Wizard - Projekt-Initialisierung       ║
╚═══════════════════════════════════════════════════════════╝
""")


def ask_choice(question: str, options: List[str], allow_multiple: bool = False) -> List[int]:
    """Interactive choice selection. EOF aborts cleanly instead of raising."""
    print(f"\n{question}")
    for i, opt in enumerate(options, 1):
        print(f"  {i}. {opt}")

    if allow_multiple:
        print("\n  (Mehrere mit Komma trennen, z.B. 1,3,4)")

    while True:
        try:
            answer = input("\nAuswahl: ").strip()
        except EOFError:
            raise SystemExit("Abbruch: keine Eingabe verfuegbar (nicht-interaktiver Modus)")
        try:
            if allow_multiple:
                indices = [int(x.strip()) - 1 for x in answer.split(",") if x.strip()]
            else:
                indices = [int(answer) - 1]

            if indices and all(0 <= i < len(options) for i in indices):
                return indices
            print("Ungueltige Auswahl, bitte erneut versuchen.")
        except ValueError:
            print("Bitte Zahlen eingeben.")


def ask_text(question: str, default: str = "") -> str:
    """Ask for text input (bounded, EOF-safe)."""
    prompt = f"\n{question}"
    if default:
        prompt += f" [{default}]"
    prompt += ": "

    try:
        answer = input(prompt).strip()
    except EOFError:
        raise SystemExit("Abbruch: keine Eingabe verfuegbar (nicht-interaktiver Modus)")
    answer = answer[:200]
    return answer if answer else default


def _scope(config: Dict) -> Dict:
    """Resolve the scope preset, falling back to MVP for unknown values."""
    return SCOPES.get(config.get("scope", "mvp"), SCOPES["mvp"])


def _write_output_file(path: Path, content: str, max_bytes: int) -> None:
    """Write generated files atomically; keep one .bak of prior content."""
    if path.exists() and path.stat().st_size > 0:
        previous = io_utils.read_text_limited(path, max_bytes)
        if previous:
            io_utils.atomic_write_text(path.with_name(path.name + ".bak"), previous, max_bytes)
            print(f"   (Backup: {path.name}.bak)")
    io_utils.atomic_write_text(path, content, max_bytes)


def generate_prompt_md(config: Dict) -> str:
    """Generate PROMPT.md content."""
    template = TEMPLATES.get(config.get("template", "rest_api"), TEMPLATES["rest_api"])
    scope = _scope(config)

    content = f"""# {config.get('name', 'my-project')}

## Ziel
{config.get('description', '')}

## Technologie-Stack
"""

    for key, value in config.get("stack", template["default_stack"]).items():
        content += f"- **{key.title()}:** {value}\n"

    content += """
## Anforderungen
"""
    for feature in config.get("features", []):
        content += f"- {feature}\n"

    content += f"""
## Scope: {scope['name']}
- Test Coverage: {scope['test_coverage']}
- Dokumentation: {scope['docs']}
- Geschaetzte Tasks: {scope['estimated_tasks']}

## Empfohlene Agents/Skills
"""

    content += "- **Orchestrierung:** `orchestrate analyze` bei Blockern, `orchestrate replan` bei Aenderungen\n"
    for agent in template.get("recommended_agents", []):
        content += f"- **{agent}:** Fuer spezialisierte Aufgaben\n"

    content += """
## Exit-Kriterien
Ralph soll stoppen wenn:
- Alle Tasks in @fix_plan.md erledigt [x]
- Keine Build-Fehler
- Tests bestanden (falls im Scope)

## Wichtige Hinweise
- Bei Blockern: `orchestrate stuck "Beschreibung"`
- Nach 10+ Tasks: `orchestrate analyze` fuer Fortschrittscheck
- Session speichern: `orchestrate summary`
"""

    return content


def generate_fix_plan_md(config: Dict) -> str:
    """Generate @fix_plan.md content."""
    template = TEMPLATES.get(config.get("template", "rest_api"), TEMPLATES["rest_api"])
    scope_key = config.get("scope", "mvp") if config.get("scope") in SCOPES else "mvp"
    scope = SCOPES[scope_key]

    content = f"""# {config.get('name', 'my-project')} - Task-Liste

Generiert: {datetime.now().strftime('%Y-%m-%d %H:%M')}
Scope: {scope['name']}

"""

    for phase_name, tasks in template["phases"]:
        content += f"## Phase: {phase_name}\n"
        for task in tasks:
            content += f"- [ ] {task}\n"
        content += "\n"

    # Add scope-specific tasks
    if scope_key in ["standard", "production"]:
        content += "## Phase: Quality Assurance\n"
        content += "- [ ] Code Review durchfuehren\n"
        content += "- [ ] Security Check\n"
        if scope_key == "production":
            content += "- [ ] Performance Optimierung\n"
            content += "- [ ] Load Testing\n"
            content += "- [ ] Monitoring Setup\n"
        content += "\n"

    content += "## Phase: Finalisierung\n"
    content += "- [ ] Dokumentation vervollstaendigen\n"
    content += "- [ ] README aktualisieren\n"
    content += "- [ ] Final Cleanup\n"

    return content


def interactive_wizard():
    """Full interactive wizard mode."""
    print_banner()
    print("Ich helfe dir, dein Projekt optimal zu definieren.\n")

    config = {}

    # Step 1: Project Type
    template_options = [f"{t['name']} - {t['description']}" for t in TEMPLATES.values()]
    choice = ask_choice("Was für ein Projekt möchtest du erstellen?", template_options)
    config["template"] = list(TEMPLATES.keys())[choice[0]]
    template = TEMPLATES[config["template"]]

    print(f"\n✓ Gewählt: {template['name']}")

    # Step 2: Project Name & Description
    config["name"] = ask_text("Wie soll das Projekt heißen?", "my-project")
    config["description"] = ask_text("Beschreibe kurz was es tun soll")

    # Step 3: Technology Stack
    print("\n📚 Technologie-Stack")
    print(f"   Standard für {template['name']}:")
    for key, value in template["default_stack"].items():
        print(f"   - {key}: {value}")

    customize = ask_text("Stack anpassen? (j/n)", "n").lower() == "j"

    if customize:
        config["stack"] = {}
        for key, default_value in template["default_stack"].items():
            if key in TECH_RECOMMENDATIONS:
                print(f"\nOptionen für {key}:")
                for tech, desc in TECH_RECOMMENDATIONS[key].items():
                    print(f"  • {tech}: {desc}")
                config["stack"][key] = ask_text(f"{key.title()}", default_value)
            else:
                config["stack"][key] = default_value

    # Step 4: Features
    common_features = [
        "Benutzer-Authentifizierung (JWT)",
        "Datenbank-Anbindung",
        "Input Validation",
        "Error Handling",
        "Logging",
        "Unit Tests",
        "API Documentation",
        "Docker Setup"
    ]

    feature_choices = ask_choice(
        "Welche Features brauchst du?",
        common_features,
        allow_multiple=True
    )
    config["features"] = [common_features[i] for i in feature_choices]

    # Step 5: Scope
    scope_options = [f"{s['name']} - {s['description']}" for s in SCOPES.values()]
    scope_choice = ask_choice("Wie umfangreich soll das Projekt sein?", scope_options)
    config["scope"] = list(SCOPES.keys())[scope_choice[0]]

    # Generate files
    print("\n" + "="*60)
    print("Generiere Projektdateien...")

    prompt_content = generate_prompt_md(config)
    fix_plan_content = generate_fix_plan_md(config)

    # Write files
    _write_output_file(Path("PROMPT.md"), prompt_content, MAX_PROMPT_BYTES)
    _write_output_file(Path("@fix_plan.md"), fix_plan_content, MAX_PLAN_BYTES)

    print("\n✅ Dateien erstellt:")
    print("   • PROMPT.md")
    print("   • @fix_plan.md")

    # Show recommendations
    print("\n📋 Empfohlene nächste Schritte:")
    print("   1. Dateien prüfen und ggf. anpassen")
    print("   2. ralph --monitor starten")
    print("   3. Bei Problemen: orchestrate stuck '...'")

    print(f"\n🤖 Empfohlene Agents für {template['name']}:")
    for agent in template.get("recommended_agents", []):
        print(f"   • {agent}")

    print("\n" + "="*60)

    return config


def quick_setup(description: str):
    """Quick setup from description (uses Gemini if available)."""
    print_banner()
    print(f"Quick Setup für: {description}\n")

    # Default to MVP REST API
    config = {
        "name": "quick-project",
        "description": description,
        "template": "rest_api",
        "scope": "mvp",
        "features": ["Input Validation", "Error Handling", "Logging"]
    }

    prompt_content = generate_prompt_md(config)
    fix_plan_content = generate_fix_plan_md(config)

    _write_output_file(Path("PROMPT.md"), prompt_content, MAX_PROMPT_BYTES)
    _write_output_file(Path("@fix_plan.md"), fix_plan_content, MAX_PLAN_BYTES)

    print("✅ Quick Setup erstellt!")
    print("\nFür bessere Ergebnisse nutze:")
    print("  python3 project_wizard.py interactive")
    print("\nOder lass Gemini planen:")
    print(f"  orchestrate init \"{description}\"")


def show_templates():
    """Show available templates."""
    print_banner()
    print("Verfügbare Projekt-Templates:\n")

    for key, template in TEMPLATES.items():
        print(f"📁 {template['name']}")
        print(f"   {template['description']}")
        print(f"   Stack: {', '.join(template['default_stack'].values())}")
        print(f"   Phasen: {len(template['phases'])}")
        print()


def main():
    import orchestrator_cli_client as llm

    llm.ensure_utf8_stdio()

    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)

    cmd = sys.argv[1]

    if cmd == "interactive":
        interactive_wizard()
    elif cmd == "quick" and len(sys.argv) >= 3:
        quick_setup(" ".join(sys.argv[2:]))
    elif cmd == "templates":
        show_templates()
    else:
        print(__doc__)
        sys.exit(1)


if __name__ == "__main__":
    main()
