
import argparse
import shutil
import sys

from cli.authoring import (
    register_authoring_commands,
    handle_script_command,
)
from cli.verification import (
    register_verification_commands,
    handle_verification_command,
)
from database.usage import get_usage_summary
from engines.research import ResearchEngine
from rich.console import Console
from rich.table import Table
from rich.panel import Panel

from config.settings import settings
from core.logger import setup_logger, logger
from database.connection import database_session
from database.models import (
    init_database,
    get_database_tables,
)


console = Console()


def show_banner() -> None:
    console.print(
        Panel.fit(
            "[bold cyan]YouTubePilot AI[/bold cyan]\n"
            "[white]Automated Video Production System[/white]\n"
            f"[dim]Version {settings.app_version}[/dim]",
            border_style="cyan",
        )
    )


def initialize() -> None:
    directories = [
        "scripts",
        "audio",
        "assets",
        "subtitles",
        "videos",
        "thumbnails",
        "temp",
    ]

    for directory in directories:
        path = settings.storage_dir / directory
        path.mkdir(parents=True, exist_ok=True)

    settings.logs_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    init_database()


def show_status() -> None:
    table = Table(title="System Status")

    table.add_column("Component", style="cyan")
    table.add_column("Value")
    table.add_column("Status")

    table.add_row(
        "Application",
        settings.app_name,
        "[green]OK[/green]",
    )

    table.add_row(
        "Python",
        sys.version.split()[0],
        "[green]OK[/green]",
    )

    table.add_row(
        "Environment",
        settings.app_env,
        "[green]OK[/green]",
    )

    table.add_row(
        "Language",
        settings.content_language,
        "[green]OK[/green]",
    )

    table.add_row(
        "Resolution",
        f"{settings.video_width}x{settings.video_height}",
        "[green]OK[/green]",
    )

    table.add_row(
        "FPS",
        str(settings.video_fps),
        "[green]OK[/green]",
    )

    table.add_row(
        "Video duration",
        f"{settings.min_duration // 60}-"
        f"{settings.max_duration // 60} minutes",
        "[green]OK[/green]",
    )

    for name, executable in [
        ("FFmpeg", settings.ffmpeg_path),
        ("FFprobe", settings.ffprobe_path),
    ]:
        path = shutil.which(executable)

        table.add_row(
            name,
            path or "Not found",
            "[green]OK[/green]"
            if path else "[red]ERROR[/red]",
        )

    try:
        with database_session() as db:
            version = db.execute(
                "SELECT sqlite_version()"
            ).fetchone()[0]

        table.add_row(
            "SQLite",
            version,
            "[green]OK[/green]",
        )

    except Exception as exc:
        table.add_row(
            "SQLite",
            str(exc),
            "[red]ERROR[/red]",
        )

    console.print(table)


def show_database() -> None:
    table = Table(title="Database Tables")

    table.add_column("Table", style="cyan")
    table.add_column("Status")

    for name in get_database_tables():
        table.add_row(name, "[green]OK[/green]")

    console.print(table)

def show_usage() -> None:
    table = Table(title="API Usage Summary")

    table.add_column("Provider")
    table.add_column("Model")
    table.add_column("Requests", justify="right")
    table.add_column("Input", justify="right")
    table.add_column("Output", justify="right")
    table.add_column("Thinking", justify="right")
    table.add_column("Total", justify="right")
    table.add_column("Cost USD", justify="right")

    rows = get_usage_summary()

    if not rows:
        console.print("[yellow]No API usage recorded[/yellow]")
        return

    for row in rows:
        cost = row["known_cost_usd"]

        if cost is None:
            cost_text = "Unknown"
        elif row["unknown_cost_requests"]:
            cost_text = f"${cost:.6f} (partial)"
        else:
            cost_text = f"${cost:.6f}"

        table.add_row(
            row["provider"],
            row["model"] or "-",
            str(row["requests"]),
            f'{row["input_tokens"]:,}',
            f'{row["output_tokens"]:,}',
            f'{row["thinking_tokens"]:,}',
            f'{row["total_tokens"]:,}',
            cost_text,
        )

    console.print(table)

def main() -> int:
    parser = argparse.ArgumentParser(
        prog="YouTubePilot AI",
        description="Automated Video Production System",
    )

    parser.add_argument(
        "--version",
        action="version",
        version=settings.app_version,
    )

    commands = parser.add_subparsers(
        dest="command",
        required=True,
    )

    commands.add_parser(
        "init",
        help="Initialize the project",
    )

    commands.add_parser(
        "status",
        help="Show system status",
    )

    commands.add_parser(
        "db",
        help="Show database tables",
    )

    commands.add_parser("usage", help="Show API usage")

    research_parser = commands.add_parser(
        "research",
        help="Research a video topic",
    )

    research_parser.add_argument(
        "--topic",
        required=True,
        help="Video topic",
    )

    research_parser.add_argument(
        "--duration",
        type=int,
        default=settings.default_duration,
        help="Target video duration in seconds",
    )
    research_parser.add_argument(
        "--allow-api", action="store_true", required=True,
        help="Explicitly allow a paid research request",
    )

    register_verification_commands(commands)
    register_authoring_commands(commands)

    args = parser.parse_args()

    setup_logger()
    show_banner()

    try:
        if args.command == "init":
            initialize()

        elif args.command == "status":
            show_status()

        elif args.command == "db":
            show_database()

        elif args.command == "usage":
            show_usage()

        elif args.command == "verify":
            handle_verification_command(
                args,
                console,
            )

        elif args.command == "script":
            handle_script_command(args)

        elif args.command == "research":

            engine = ResearchEngine()

            output_path = engine.run(
                topic=args.topic,
                target_duration=args.duration,
            )

            console.print(
                "[green]Research completed[/green]"
            )

            console.print(str(output_path))

        return 0

    except Exception:
        logger.exception("Application failed")
        return 1

    finally:
        logger.complete()


if __name__ == "__main__":
    sys.exit(main())