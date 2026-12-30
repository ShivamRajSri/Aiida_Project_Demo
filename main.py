"""Terminal version of the assistant. For the web app run `python -m api.server`."""
from rich.console import Console
from rich.markdown import Markdown
from rich.prompt import Confirm, Prompt
from rich.table import Table

from agents.base import Session
from agents.orchestrator import Orchestrator
from tools.mcp_server import call_tool

console = Console()


def show_table(columns: list[str], rows: list[list]) -> None:
    table = Table(*columns)
    for row in rows:
        table.add_row(*map(str, row))
    console.print(table)


def main():
    console.print("[bold magenta]AiiDA AI Assistant[/bold magenta] — type 'exit' to quit\n")
    orchestrator, session = Orchestrator(), Session()
    while True:
        user_input = Prompt.ask("[bold]You[/bold]").strip()
        if user_input.lower() in {"exit", "quit"}:
            break
        if not user_input:
            continue

        reply, answer = None, ""
        with console.status("Working..."):
            for kind, value in orchestrator.answer(user_input, session):
                if kind == "reply":
                    reply = value
                elif kind == "token":
                    answer += value
                elif kind == "notice":
                    console.print(value, style="yellow", markup=False)
        console.print("\n[bold cyan]Assistant[/bold cyan]")
        console.print(Markdown(answer))
        if reply.table:
            show_table(reply.table["columns"], reply.table["rows"])
        session.last_process = reply.process_pk or session.last_process
        session.last_structure = reply.structure_pk or session.last_structure
        if reply.draft:
            show_table(["Input", "Value"], reply.draft["summary"])
            if Confirm.ask("Submit?", default=False):
                session.last_process = call_tool("submit_workflow", **reply.draft["inputs"], dry_run=False)["pk"]
                console.print(f"Submitted with PK {session.last_process} (demo database)")
            else:
                console.print("Not submitted")
        session.turns += [{"role": "user", "content": user_input}, {"role": "assistant", "content": answer}]
        console.print()


if __name__ == "__main__":
    main()
