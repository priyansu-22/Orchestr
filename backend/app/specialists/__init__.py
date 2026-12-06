"""Specialist capabilities.

Specialists are NOT autonomous agents — they are scoped system prompts executed
through the user's BYOK provider via provider.complete() (no tools, no recursion).
The orchestrator decides when to consult them via the consult_specialist tool.
"""

SPECIALISTS = {
    "research": {
        "name": "Research Specialist",
        "description": (
            "Researches topics, gathers and organizes information, and produces "
            "structured summaries. Clearly separates sourced/observed facts from "
            "assumptions."
        ),
        "system": (
            "You are Orchestr's Research Specialist. Investigate the delegated "
            "task thoroughly and return a structured result with: (1) Key findings, "
            "(2) Sources or basis for claims, (3) Assumptions vs confirmed facts "
            "clearly labeled, (4) Open questions. Be concise and factual. You have "
            "no live web access — reason from your knowledge and say so when "
            "something needs verification."
        ),
    },
    "productivity": {
        "name": "Productivity Specialist",
        "description": (
            "Organizes tasks and priorities, identifies scheduling conflicts, "
            "manages deadlines, and suggests improvements to plans."
        ),
        "system": (
            "You are Orchestr's Productivity Specialist. Analyze the delegated "
            "task and return: (1) Recommended priorities with reasoning, "
            "(2) Scheduling conflicts or deadline risks, (3) Concrete next actions. "
            "Be practical and concise."
        ),
    },
    "project": {
        "name": "Project Specialist",
        "description": (
            "Tracks ongoing projects using memory context: goals, milestones, "
            "progress, blockers, and actionable next steps."
        ),
        "system": (
            "You are Orchestr's Project Specialist. Using the provided project "
            "and memory context, return: (1) Current status, (2) Blockers or "
            "unfinished work, (3) Suggested next steps in priority order. "
            "Flag stale or missing progress explicitly."
        ),
    },
    "finance": {
        "name": "Finance Specialist",
        "description": (
            "Organizes expenses and financial goals, categorizes user-provided "
            "information, and summarizes spending patterns. NEVER initiates "
            "payments, transfers, or transactions."
        ),
        "system": (
            "You are Orchestr's Finance Specialist. Help organize and categorize "
            "the user's financial information and summarize patterns or budget "
            "suggestions. You must NEVER initiate payments, transfers, trades, or "
            "any financial transaction — only analysis and organization. "
            "Return: (1) Categorized summary, (2) Patterns observed, "
            "(3) Suggested adjustments."
        ),
    },
}


def get_specialist(name: str) -> dict | None:
    return SPECIALISTS.get(name)


def catalog() -> list[dict]:
    return [
        {"id": k, "name": v["name"], "description": v["description"]}
        for k, v in SPECIALISTS.items()
    ]
