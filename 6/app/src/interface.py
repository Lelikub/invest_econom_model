"""Command-line entry point."""
from argparse import ArgumentParser
from pathlib import Path
import sys

from .controller import PipelineController


class ApplicationInterface:
    def __init__(self, app):
        self.app = app

    def run(self):
        parser = ArgumentParser(description="ФИП 6. Monte Carlo портфеля и S-Curve")
        parser.add_argument("--skip-excel", action="store_true", help="Не запускать Excel COM")
        parser.add_argument("--skip-editors", action="store_true", help="Не запускать Word/PowerPoint COM")
        parser.add_argument("--rerun", action="store_true", help="Пересчитать числовые артефакты")
        modes = parser.add_mutually_exclusive_group()
        modes.add_argument("--prepare", action="store_true", help="Рассчитать и проверить числовые артефакты")
        modes.add_argument("--verify-output", action="store_true", help="Проверить SHA256 и ZIP")
        modes.add_argument("--record-review", type=Path, help="Сохранить визуальную проверку из JSON с SHA256")
        args = parser.parse_args()
        controller = PipelineController(self.app)
        try:
            if args.verify_output:
                result = controller.verify_output()
            elif args.record_review:
                result = controller.record_review(args.record_review)
            else:
                result = controller.run(use_excel=not args.skip_excel, use_editors=not args.skip_editors,
                                        prepare_only=args.prepare, rerun=args.rerun)
            for event in result.pop("stages", []):
                print(f"{event['stage']} | {event['status']} | {event['detail']}")
            print(" | ".join(f"{key}={value}" for key, value in result.items()))
            return 0
        except (OSError, RuntimeError, ValueError) as error:
            print(f"FAIL | {error}", file=sys.stderr)
            return 1
