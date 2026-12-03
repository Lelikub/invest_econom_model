"""Durable run events, subprocess evidence and documented defect experiments."""
from collections import Counter
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import traceback

from ..repositories import write_csv


MOSCOW = timezone(timedelta(hours=3))


class Harness:
    def __init__(self, app, run_id):
        self.app, self.run_id = app, run_id
        self.logs = app / "logs"
        self.logs.mkdir(exist_ok=True)
        self.events = []
        self.started = self.last = time.perf_counter()
        self.context = {}
        for name in ("execution.log", "events.jsonl", "tests.log", "office.log"):
            (self.logs / name).write_text("", encoding="utf-8")

    def emit(self, stage, status, detail, artifacts=()):
        now = time.perf_counter()
        when = datetime.now(MOSCOW).isoformat(timespec="seconds")
        row = dict(run_id=self.run_id, time=when, stage=stage, status=status,
                   level={"FAIL":"ERROR", "WARN":"WARNING", "BLOCKED":"WARNING",
                          "PARTIAL":"WARNING", "NOT_EXECUTED":"WARNING"}.get(status,"INFO"),
                   seconds=round(now-self.last, 4), total_seconds=round(now-self.started, 4),
                   artifacts=list(artifacts), detail=detail, **self.context)
        self.last = now
        self.events.append(row)
        with (self.logs / "events.jsonl").open("a", encoding="utf-8") as file:
            file.write(json.dumps(row, ensure_ascii=False)+"\n")
        with (self.logs / "execution.log").open("a", encoding="utf-8") as file:
            file.write(f"{when} | {stage} | {status} | {detail}\n")

    def failure(self):
        with (self.logs / "failure_traceback.log").open("a", encoding="utf-8") as stream:
            stream.write(f"\nRun {self.run_id}\n{traceback.format_exc()}\n")

    def process(self, command, timeout):
        environment = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")
        return subprocess.run(command, cwd=self.app, env=environment, timeout=timeout,
                              capture_output=True, encoding="utf-8", errors="replace")

    def office(self, mode, path, timeout, enabled):
        if not enabled:
            return dict(status="NOT_EXECUTED", reason="Office disabled by CLI")
        command = [sys.executable, "-m", "src.reporting.office_worker", mode, str(path)]
        try:
            run = self.process(command, timeout)
        except subprocess.TimeoutExpired as error:
            info = dict(status="NOT_EXECUTED", reason=str(error))
        else:
            info = (json.loads(run.stdout.strip().splitlines()[-1]) if run.returncode == 0
                    else dict(status="NOT_EXECUTED", reason=run.stderr.strip(), returncode=run.returncode))
        with (self.logs / "office.log").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(dict(command=command, **info), ensure_ascii=False) + "\n")
        return info

    def tests(self, output):
        command = [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"]
        run = self.process(command, 120)
        detail = run.stdout + run.stderr
        (self.logs / "tests.log").write_text(
            f"{' '.join(command)}\nreturncode={run.returncode}\n\n{detail}", encoding="utf-8")
        rows = []
        for line in detail.splitlines():
            match = re.match(r"(\w+) \(([^)]+)\) \.\.\. (.+)", line)
            if match:
                test, context, observed = match.groups()
                rows.append(dict(test=test, context=context, observed=observed,
                                 status="PASS" if observed == "ok" else "FAIL"))
        if rows:
            write_csv(output / "tables" / "test_results.csv", rows)
        report = dict(passed=sum(r["status"]=="PASS" for r in rows),
                      failed=sum(r["status"]=="FAIL" for r in rows), returncode=run.returncode)
        self.emit("7 · unittest", "PASS" if run.returncode == 0 and report["passed"] else "FAIL",
                  str(report), ("logs/tests.log", "tables/test_results.csv"))
        if run.returncode or not rows:
            raise RuntimeError("Unit suite failed or was empty. See logs/tests.log.")
        return report

    def export(self, output, validation, reconciliation, defects, test_report):
        lines = ["# Harness Log — практическая работа № 6", "", "## 1.0 Валидация", "",
                 "| Проверка | Статус | Наблюдение |", "|---|---|---|"]
        for v in validation:
            lines.append(f"| {v.name} | {v.status} | {v.detail.replace('|', '/')} |")
        lines.extend(("", "## Независимая сверка и тесты", "",
                      f"- Excel и PDF — {dict(Counter(r['status'] for r in reconciliation))}.",
                      f"- Модульные и интеграционные тесты — {test_report['passed']} прошли, "
                      f"{test_report['failed']} завершились с ошибкой.",
                      "- Численные результаты 1.5(а, б, г) — dependence.csv и conventions.csv.",
                      "- Численная сверка 1.5(в), Excel Weighted — reconciliation.csv.",
                      "", "## Подтвержденные дефекты", ""))
        for row in defects:
            lines.extend((f"### {row['id']} · {row['kind']}", "",
                          f"- Источник — {row['source']}. Тест — {row['test']}.",
                          f"- Ожидание — {row['expected']}. Наблюдение — {row['observed']}.",
                          f"- Числовой эффект — {row['effect']}.",
                          f"- Исправление — {row['fix']}. Повторная проверка — {row['retest']}.", ""))
        real = sum(row["kind"] == "real" for row in defects)
        lines.extend(("Контролируемые мутации относятся к воспроизводящим экспериментам. "
                      f"Реальных ошибок реализации зафиксировано {real}.",
                      "", "## Хронология", ""))
        lines.extend(f"- {e['stage']} · {e['status']} · {e['detail']}" for e in self.events)
        (output / "HARNESS_LOG.md").write_text("\n".join(lines)+"\n", encoding="utf-8")
