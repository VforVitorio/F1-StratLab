"""Choose the local ChatGPT account and model used by CLI and Arcade."""

import argparse
import os
from dataclasses import asdict

from src.f1_strat_manager.chatgpt_auth import ChatGPTAuth, ChatGPTAuthError
from src.f1_strat_manager.chatgpt_credentials import CredentialError, CredentialStore
from src.f1_strat_manager.chatgpt_responses import ChatGPTResponsesError
from src.f1_strat_manager.plan_selection import (
    EFFORTS,
    PlanSelection,
    PlanSelectionError,
    list_plan_models,
)


def _choose(labels: list[str], prompt: str) -> int:
    for index, label in enumerate(labels, 1):
        print(f"  {index}. {label}")
    raw = input(prompt).strip()
    if not raw.isdecimal() or len(raw) > 5 or not 1 <= int(raw) <= len(labels):
        raise SystemExit("Selection cancelled.")
    return int(raw) - 1


def _effort(available: tuple[str, ...]) -> str | None:
    levels = [value for value in available if value in EFFORTS]
    if not levels:
        return None
    level = input(f"Reasoning ({', '.join(levels)}, Enter for default): ").strip().lower()
    if level and level not in levels:
        raise PlanSelectionError("Unsupported reasoning effort.")
    return level or None


def main() -> None:
    """Run account setup without selecting a provider or invoking a model."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sign-out", action="store_true", help="Disconnect a saved account.")
    args = parser.parse_args()
    auth = ChatGPTAuth()
    try:
        accounts = auth.connections()
        labels = [
            f"{c.connection_id[:12]} ({'authorized' if c.authorized else 'needs review'})"
            for c in accounts
        ]
        if args.sign_out:
            if not labels:
                parser.exit(0, "No saved account.\n")
            account = accounts[_choose(labels, "Account to disconnect (Enter cancels): ")]
            auth.sign_out(account.connection_id)
            return
        print("ChatGPT for F1 StratLab | CLI and Arcade")
        print("Setup sends no prompts. Later requests use your plan only if you choose ChatGPT.")
        print(
            "Requests may use extra ChatGPT credits after your included usage runs out "
            "if your ChatGPT app limits allow it."
        )
        print("Manage your limits before a race at https://chatgpt.com/settings/usage")
        index = _choose([*labels, "Continue with ChatGPT"], "Account (Enter cancels): ")
        account = accounts[index] if index < len(accounts) else auth.connect()
        if not account.authorized:
            if input("Review plan access with OpenAI? [y/N] ").strip().lower() != "y":
                return
            account = auth.connect(account.connection_id, force_consent=True)
        if not account.authorized:
            parser.exit(1, "Plan access was not granted.\n")
        models = list_plan_models(account.connection_id)
        if not models:
            parser.exit(1, "No visible models for this account.\n")
        slugs = [m.slug for m in models]
        specialist = slugs[_choose(slugs, "Specialist model (Enter cancels): ")]
        effort = _effort(models[slugs.index(specialist)].efforts)
        override = input("Choose different settings for the orchestrator? [y/N] ")
        orchestrator = None
        reasoning = None
        if override.strip().lower() == "y":
            orchestrator = slugs[_choose(slugs, "Orchestrator model (Enter cancels): ")]
            reasoning = _effort(models[slugs.index(orchestrator)].efforts)
        choice = PlanSelection(account.connection_id, specialist, effort, orchestrator, reasoning)
        CredentialStore().save_selection(asdict(choice))
        print(f"Saved specialists {choice.model}, orchestrator {choice.for_orchestrator().model}.")
        print("Choose --provider chatgpt to use this plan.")
        if any(name in os.environ for name in ("F1_CHATGPT_CONNECTION_ID", "F1_CHATGPT_MODEL")):
            print("F1_CHATGPT_* environment settings override the saved selection.")
    except (ChatGPTAuthError, ChatGPTResponsesError, CredentialError, PlanSelectionError) as exc:
        parser.exit(1, f"{exc}\n")
    except (KeyboardInterrupt, EOFError):
        parser.exit(1, "Selection cancelled.\n")


if __name__ == "__main__":
    main()
