#!/usr/bin/env python3
"""Static project templates, technology recommendations and scope presets.

Pure data - no imports, no side effects, so the wizard stays small and this
module can be unit tested or diffed easily.
"""

# Project Templates
TEMPLATES = {
    "web_fullstack": {
        "name": "Web Application (Fullstack)",
        "description": "Frontend + Backend + Database",
        "default_stack": {
            "backend": "Python + FastAPI",
            "frontend": "React + TypeScript",
            "database": "PostgreSQL",
            "auth": "JWT"
        },
        "phases": [
            ("Setup", ["Projektstruktur anlegen", "Dependencies installieren", "Datenbank-Schema erstellen"]),
            ("Backend", ["API-Endpunkte definieren", "Datenbank-Models erstellen", "Business Logic implementieren"]),
            ("Auth", ["User-Registration", "Login/Logout", "JWT Token Handling"]),
            ("Frontend", ["Komponenten erstellen", "API-Integration", "Routing einrichten"]),
            ("Testing", ["Unit Tests Backend", "Integration Tests", "E2E Tests"]),
            ("Deployment", ["Docker Setup", "Environment Config", "CI/CD Pipeline"])
        ],
        "recommended_agents": ["api-architect", "security-reviewer", "web-app-architect"],
        "skills": ["orchestrate", "memory"]
    },
    "rest_api": {
        "name": "REST API Service",
        "description": "Backend-only API service",
        "default_stack": {
            "backend": "Python + FastAPI",
            "database": "PostgreSQL",
            "docs": "OpenAPI/Swagger"
        },
        "phases": [
            ("Setup", ["Projektstruktur", "Dependencies", "Config Management"]),
            ("Database", ["Schema Design", "Models", "Migrations"]),
            ("API", ["Endpunkte implementieren", "Validation", "Error Handling"]),
            ("Auth", ["Authentication", "Authorization", "Rate Limiting"]),
            ("Testing", ["Unit Tests", "Integration Tests", "API Tests"]),
            ("Docs", ["OpenAPI Schema", "README", "Examples"])
        ],
        "recommended_agents": ["api-architect", "security-reviewer"],
        "skills": ["orchestrate"]
    },
    "cli_tool": {
        "name": "CLI Tool",
        "description": "Command-line application",
        "default_stack": {
            "language": "Python",
            "cli_framework": "Click/Typer",
            "config": "TOML/YAML"
        },
        "phases": [
            ("Setup", ["Projektstruktur", "CLI Framework Setup", "Config Handling"]),
            ("Commands", ["Hauptkommandos implementieren", "Subcommands", "Options/Arguments"]),
            ("Features", ["Core Logic", "Error Handling", "Output Formatting"]),
            ("UX", ["Help Texts", "Progress Bars", "Colors/Styling"]),
            ("Testing", ["Unit Tests", "Integration Tests", "CLI Tests"]),
            ("Distribution", ["PyPI Setup", "Executable Build", "README"])
        ],
        "recommended_agents": ["docs-architect"],
        "skills": ["orchestrate"]
    },
    "automation": {
        "name": "Automation Script",
        "description": "Workflow automation, scripting",
        "default_stack": {
            "language": "Python",
            "scheduling": "Optional (cron/schedule)",
            "logging": "loguru"
        },
        "phases": [
            ("Setup", ["Script-Struktur", "Dependencies", "Config"]),
            ("Core", ["Hauptlogik implementieren", "Error Handling", "Logging"]),
            ("Integration", ["API-Calls", "File Operations", "Data Processing"]),
            ("Testing", ["Unit Tests", "Mocks für externe Services"]),
            ("Deployment", ["Scheduling Setup", "Monitoring", "Alerting"])
        ],
        "recommended_agents": [],
        "skills": ["orchestrate"]
    }
}

# Technology Recommendations
TECH_RECOMMENDATIONS = {
    "backend": {
        "Python + FastAPI": "Modern, async, automatische Docs. Empfohlen für APIs.",
        "Python + Flask": "Einfach, flexibel. Gut für kleinere Projekte.",
        "Node.js + Express": "JavaScript überall. Großes Ecosystem.",
        "Go + Gin": "Performance, einfache Deployment. Gut für Microservices.",
    },
    "frontend": {
        "React + TypeScript": "Industriestandard, große Community.",
        "Vue.js": "Sanfte Lernkurve, gut dokumentiert.",
        "Svelte": "Kompiliert zu vanilla JS, sehr performant.",
        "HTMX": "Einfach, serverseitig. Gut für MVPs.",
    },
    "database": {
        "PostgreSQL": "Robust, feature-reich. Empfohlen für Production.",
        "SQLite": "Eingebettet, kein Server. Perfekt für MVPs.",
        "MongoDB": "Dokumentenbasiert, flexibles Schema.",
        "Redis": "In-Memory, Cache, Queues.",
    }
}

# Scope Definitions
SCOPES = {
    "mvp": {
        "name": "MVP (Minimal Viable Product)",
        "description": "Schnell, nur essenzielle Features",
        "test_coverage": "Basic",
        "docs": "Minimal",
        "security": "Basic",
        "estimated_tasks": "10-15"
    },
    "standard": {
        "name": "Standard",
        "description": "Solide Basis mit Tests und Docs",
        "test_coverage": "70%+",
        "docs": "README + API Docs",
        "security": "Standard Practices",
        "estimated_tasks": "20-30"
    },
    "production": {
        "name": "Production-Ready",
        "description": "Vollständig mit Security, Monitoring, CI/CD",
        "test_coverage": "90%+",
        "docs": "Vollständig",
        "security": "Security Review",
        "estimated_tasks": "40+"
    }
}


