"""StatLine command-line entry point."""

from __future__ import annotations

import sys


def main() -> None:
    try:
        import click

        from statline.app.cli.main import app
        from statline.app.cli.types import SLAPIHttpError, SLAPIResponseError
    except ModuleNotFoundError as error:
        missing = (error.name or "").split(".", 1)[0]

        if missing in {"click", "httpx2", "typer", "textual"}:
            print(
                "StatLine App is not installed. Install it with: pip install 'statline[app]'",
                file=sys.stderr,
            )
            raise SystemExit(2) from None

        raise

    try:
        app()
    except click.exceptions.Exit as error:
        raise SystemExit(error.exit_code) from None
    except KeyboardInterrupt:
        raise SystemExit(130) from None
    except (OSError, SLAPIHttpError, SLAPIResponseError) as error:
        print(f"Error: {error}", file=sys.stderr)
        raise SystemExit(1) from None
