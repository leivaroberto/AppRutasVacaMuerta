from __future__ import annotations

import argparse
import asyncio
import logging
import sys

from app.config import Settings
from app.scheduler import run_scheduler
from app.service import create_report, preview_report


def parser() -> argparse.ArgumentParser:
    command = argparse.ArgumentParser(
        description="Alertas de rutas y clima para Vaca Muerta"
    )
    actions = command.add_mutually_exclusive_group(required=True)
    actions.add_argument(
        "--run", action="store_true", help="Ejecutar el scheduler diario"
    )
    actions.add_argument(
        "--send-now", action="store_true", help="Generar y enviar un reporte"
    )
    actions.add_argument(
        "--preview",
        action="store_true",
        help="Mostrar el reporte sin enviarlo a Telegram",
    )
    return command


async def async_main(args: argparse.Namespace) -> int:
    settings = Settings.from_env()
    if args.run:
        await run_scheduler(settings)
    elif args.send_now:
        report = await create_report(settings)
        logging.info("Reporte enviado; errores de consulta: %s", report.had_errors)
    else:
        report = await preview_report(settings)
        sys.stdout.buffer.write((report.text + "\n").encode("utf-8"))
    return 0


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    try:
        return asyncio.run(async_main(parser().parse_args()))
    except (OSError, ValueError, RuntimeError) as exc:
        logging.error("%s", exc)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
