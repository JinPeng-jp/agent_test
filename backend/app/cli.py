import asyncio
import json
import sys
from pathlib import Path
from typing import Optional

from app.env_bootstrap import load_repo_dotenv

load_repo_dotenv()

import typer
import uvicorn
from rich.console import Console
from rich.markdown import Markdown

from app.core import store
from app.core.config import get_settings
from app.core.document_context import merge_system_with_documents
from app.core.llm import chat_completion, chat_completion_stream, with_system_prompt

app = typer.Typer(no_args_is_help=True)
console = Console()


@app.command()
def serve(
    host: str = typer.Option("127.0.0.1", help="Bind host"),
    port: int = typer.Option(8000, help="Port"),
    reload: bool = typer.Option(False, help="Enable autoreload"),
) -> None:
    """Start the FastAPI server."""
    uvicorn.run("app.main:app", host=host, port=port, reload=reload)


@app.command()
def chat(
    session_id: Optional[str] = typer.Option(None, help="Existing session UUID"),
    model: Optional[str] = typer.Option(None, help="Override model"),
    temperature: float = typer.Option(0.7, help="Sampling temperature"),
    system_prompt: Optional[str] = typer.Option(None, help="System prompt"),
    stream: bool = typer.Option(True, help="Stream tokens to the terminal"),
) -> None:
    """Interactive terminal chat (uses same SQLite store as the API)."""
    asyncio.run(_chat_async(session_id, model, temperature, system_prompt, stream))


async def _chat_async(
    session_id: str | None,
    model: str | None,
    temperature: float,
    system_prompt: str | None,
    stream: bool,
) -> None:
    await store.init_db()
    s = get_settings()
    if not s.openai_api_key:
        console.print("[red]Set OPENAI_API_KEY in .env[/red]")
        raise typer.Exit(1)

    sid = session_id
    if not sid:
        sid = await store.create_session()
        console.print(f"[dim]New session {sid}[/dim]")

    use_model = model or s.default_model
    use_tools = s.enable_tools

    console.print("[dim]Ctrl+C to exit. /new for new session.[/dim]")

    while True:
        try:
            line = console.input("[bold green]You> [/bold green]").strip()
        except (EOFError, KeyboardInterrupt):
            console.print()
            break
        if not line:
            continue
        if line == "/new":
            sid = await store.create_session()
            console.print(f"[dim]New session {sid}[/dim]")
            continue

        history = await store.load_messages(sid)
        user_msg = {"role": "user", "content": line}
        await store.append_message(sid, user_msg)
        base = history + [user_msg]
        doc_text = await store.documents_context_text(sid, 24_000)
        merged_sys = merge_system_with_documents(system_prompt, doc_text)
        messages = with_system_prompt(base, merged_sys)
        start_len = len(messages)

        title_row = await store.get_session(sid)
        if title_row and title_row.get("title") in ("", "新对话") and len(history) == 0:
            snippet = line.strip().replace("\n", " ")[:40]
            if snippet:
                await store.update_session_title(sid, snippet)

        if stream:
            err = None
            async for ev in chat_completion_stream(
                messages,
                model=use_model,
                temperature=temperature,
                use_tools=use_tools,
            ):
                if ev["type"] == "delta":
                    console.print(ev["text"], end="", highlight=False, markup=False)
                elif ev["type"] == "done":
                    api_messages = ev["api_messages"]
                    for m in api_messages[start_len:]:
                        await store.append_message(sid, m)
                elif ev["type"] == "error":
                    err = ev["message"]
            console.print()
            if err:
                console.print(f"[red]{err}[/red]")
        else:
            try:
                assistant, api_messages = await chat_completion(
                    messages,
                    model=use_model,
                    temperature=temperature,
                    use_tools=use_tools,
                )
                for m in api_messages[start_len:]:
                    await store.append_message(sid, m)
                content = assistant.get("content") or ""
                console.print(Markdown(content))
            except Exception as e:  # noqa: BLE001
                console.print(f"[red]{e}[/red]")


@app.command("export")
def export_session(
    session_id: str = typer.Argument(..., help="Session UUID"),
    fmt: str = typer.Option("md", "--format", help="md or json"),
    out: Optional[Path] = typer.Option(None, help="Output file (default: stdout)"),
) -> None:
    """Export a session to Markdown or JSON."""

    async def _go() -> None:
        await store.init_db()
        if fmt == "md":
            text = await store.export_session_markdown(session_id)
            if text is None:
                console.print("[red]Session not found[/red]")
                raise typer.Exit(1)
            payload = text
        elif fmt == "json":
            data = await store.export_session_json(session_id)
            if data is None:
                console.print("[red]Session not found[/red]")
                raise typer.Exit(1)
            payload = json.dumps(data, ensure_ascii=False, indent=2)
        else:
            console.print("[red]--format must be md or json[/red]")
            raise typer.Exit(1)

        if out:
            out.write_text(payload, encoding="utf-8")
            console.print(f"[green]Wrote {out}[/green]")
        else:
            sys.stdout.write(payload)
            if not payload.endswith("\n"):
                sys.stdout.write("\n")

    asyncio.run(_go())


def main() -> None:
    app()


if __name__ == "__main__":
    main()
