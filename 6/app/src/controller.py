"""Coordinate verified calculation, rendering, publication, and archive checks."""
from datetime import datetime
import hashlib
from importlib.metadata import PackageNotFoundError, version
import json
from pathlib import Path
import shutil
import subprocess
import sys
import uuid

from .reporting.audit import (inventory, office_audit, package, review_outputs,
                              verify_inventory, verify_package)
from .repositories import DataRepository, sha, write_csv, write_json
from .services.calculation import calculate
from .services.harness import Harness, MOSCOW


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def package_versions():
    out = {}
    for name in ("numpy", "scipy", "matplotlib", "openpyxl", "python-docx", "python-pptx",
                 "PyMuPDF", "pywin32"):
        try:
            out[name] = version(name)
        except PackageNotFoundError:
            out[name] = None
    return out


class PipelineController:
    def __init__(self, app):
        self.app = app
        self.repository = DataRepository(app)
        self.output = app / "output"

    def git_commit(self):
        try:
            result = subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.app, capture_output=True,
                                    text=True, timeout=5, check=False)
            return result.stdout.strip() if result.returncode == 0 else None
        except (OSError, subprocess.TimeoutExpired):
            return None

    def numerical_key(self, inputs, versions, use_excel):
        relevant = {}
        for folder in ("calculators", "services"):
            relevant[folder] = inventory(self.app / "src" / folder)
        relevant["root"] = {name: sha(self.app / "src" / name) for name in ("models.py", "repositories.py")}
        relevant["reporting"] = {
            name: sha(self.app / "src" / "reporting" / name)
            for name in ("tables.py", "excel.py", "office_worker.py")
        }
        relevant["tests"] = inventory(self.app / "tests")
        relevant["defects"] = sha(self.app / "docs" / "development_observations.json")
        key = dict(inputs=inputs, versions=versions, python=sys.version, numeric=relevant,
                   excel=use_excel)
        return hashlib.sha256(json.dumps(key, sort_keys=True).encode()).hexdigest()

    def prepare(self, harness, use_excel, inputs, versions, rerun=False):
        root = self.app / ".cache"
        root.mkdir(exist_ok=True)
        key = self.numerical_key(inputs, versions, use_excel)
        cache = root / ("numerical-" + key)
        marker = cache / "certificate.json"
        if marker.is_file() and not rerun:
            certificate = read_json(marker)
            # If native Excel was unavailable before, retry it on the next fresh run.
            if certificate["excel"] == "RECALCULATED" or not use_excel:
                try:
                    verify_inventory(cache, certificate["files"])
                except RuntimeError as error:
                    harness.emit("Кэш", "WARN", str(error))
                else:
                    for name in ("tests.log", "office.log"):
                        cached_log = cache / "evidence" / name
                        if cached_log.is_file():
                            shutil.copyfile(cached_log, harness.logs / name)
                    summary = read_json(cache / "summary.json")
                    harness.context.update(n=summary["n"], seed=summary["seed"])
                    harness.emit("1.0–1.5 · Проверенный кэш", "PASS",
                                 f"SHA256 {key}; повторный расчет пропущен")
                    return cache, key
        temp = root / ("numerical-" + harness.run_id)
        temp.mkdir()
        (temp / "tables").mkdir()
        summary = calculate(self.repository, temp, harness, use_excel)
        (temp / "evidence").mkdir()
        for name in ("tests.log", "office.log", "events.jsonl", "execution.log"):
            source = harness.logs / name
            if source.is_file():
                shutil.copyfile(source, temp / "evidence" / name)
        write_json(temp / "certificate.json",
                   dict(key=key, excel=summary["excel"]["status"], files=inventory(temp)))
        superseded = root / (cache.name + "-superseded-" + harness.run_id)
        if cache.exists():
            cache.rename(superseded)
        try:
            temp.rename(cache)
        except OSError:
            if superseded.exists():
                superseded.rename(cache)
            raise
        return cache, key

    def run(self, *, use_excel, use_editors, prepare_only=False, rerun=False):
        run_id = datetime.now(MOSCOW).strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:6]
        harness = Harness(self.app, run_id)
        inputs = {}
        try:
            inputs = {name: sha(path) for name, path in self.repository.sources().items()}
            harness.context["input_sha256"] = inputs
            versions = package_versions()
            cache, key = self.prepare(harness, use_excel, inputs, versions, rerun)
            if prepare_only:
                return dict(status="PREPARED", cache=str(cache), stages=harness.events)
            from .reporting.charts import generate_charts
            from .reporting.documents import generate_documents
            from .reporting.presentation import generate_presentation

            staged = self.app / (".run-" + run_id)
            shutil.copytree(cache, staged, ignore=shutil.ignore_patterns("certificate.json", "evidence"))
            summary = read_json(staged / "summary.json")
            charts = generate_charts(staged, summary)
            write_csv(staged / "tables" / "chart_catalog.csv", charts)
            harness.emit("8 · Графики", "PASS", f"{len(charts)} графиков прошли численный аудит",
                         ("tables/chart_catalog.csv",))
            generate_documents(staged, summary, self.app / "docs")
            generate_presentation(staged, summary)
            editor = harness.office("documents", staged, self.repository.load().settings.office_timeout_seconds,
                                    use_editors)
            native = office_audit(staged)
            harness.emit("9 · Документы", "PASS" if all(r["native"]=="PASS" for r in native) else "PARTIAL",
                         editor["status"], ("tables/office_audit.csv",))
            limitations = self.limitations(summary, editor, False)
            manifest = dict(status="PARTIAL", run_id=run_id, time=datetime.now(MOSCOW).isoformat(),
                            branch_commit=self.git_commit(), seed=summary["seed"], n=summary["n"],
                            versions=versions, python=sys.version, inputs=inputs, numerical_key=key,
                            settings=read_json(self.app / "config.json"), tests=summary["tests"],
                            excel=summary["excel"], reconciliation=summary["reconciliation"],
                            editor=editor, charts=len(charts), visual="NOT_EXECUTED", limitations=limitations)
            self.finalize(staged, manifest, harness)
            self.publish(staged, run_id)
            return dict(status=manifest["status"], stages=harness.events)
        except Exception as error:
            harness.failure()
            harness.emit("Пайплайн", "FAIL", f"{type(error).__name__}: {error}")
            write_json(harness.logs / "failed_manifest.json", dict(status="FAIL", run_id=run_id,
                       inputs=inputs, detail=str(error), stages=harness.events))
            raise

    @staticmethod
    def limitations(summary, editor, reviewed):
        restrictions = []
        if not summary["reconciliation"].get("PASS"):
            restrictions.append("Независимый пересчет Excel не был выполнен.")
        if editor["status"] != "OPENED_AND_RENDERED":
            restrictions.append("Проверка экспорта Word/PowerPoint не завершена.")
        if not reviewed:
            restrictions.append("Визуальная проверка графиков и офисных страниц ожидает подтверждения SHA256.")
        if not summary["stress_complete"]:
            restrictions.append("Не все стресс-точки найдены и подтверждены.")
        if summary["reserve_sizing"][0].get("status") == "BLOCKED":
            restrictions.append("Размер резерва не определен из-за отсутствия условной выборки.")
        if sum(d["kind"] == "real" for d in summary["defects"]) < 3:
            restrictions.append("Три отдельные ошибки реализации не обнаружены. "
                                "В Harness Log дополнительно задокументированы дефекты источников и мутации.")
        return restrictions

    def finalize(self, folder, manifest, harness=None):
        if harness:
            count = len(inventory(folder, ("run_manifest.json", "package_manifest.json",
                                          "FIP_6_Monte_Carlo.zip")))
            harness.emit("10 · Комплект", "PASS", f"{count} файлов результатов",
                         ("run_manifest.json", "package_manifest.json", "FIP_6_Monte_Carlo.zip"))
            manifest["stages"] = harness.events
            with (folder / "HARNESS_LOG.md").open("a", encoding="utf-8") as log:
                log.write("\n## Отчетность и сборка\n\n")
                for event in harness.events[-3:]:
                    log.write(f"- {event['stage']} · {event['status']} · {event['detail']}\n")
        manifest["files"] = inventory(folder, ("run_manifest.json", "package_manifest.json",
                                               "FIP_6_Monte_Carlo.zip"))
        write_json(folder / "run_manifest.json", manifest)
        package(self.app, folder, self.repository, manifest["status"])

    def publish(self, staged, run_id):
        # Successful replacement preserves the previous result if publication fails.
        backup = self.app / (".run-previous-" + run_id)
        if self.output.exists():
            self.output.rename(backup)
        try:
            staged.rename(self.output)
        except OSError:
            if backup.exists():
                backup.rename(self.output)
            raise
        if backup.exists() and backup.resolve().parent == self.app.resolve():
            shutil.rmtree(backup)

    def verify_output(self):
        manifest = read_json(self.output / "run_manifest.json")
        verify_inventory(self.output, manifest["files"])
        archive = self.output / "FIP_6_Monte_Carlo.zip"
        if archive.is_file():
            count = verify_package(archive)
        else:
            packaged = read_json(self.app / "package_manifest.json")
            verify_inventory(self.app, packaged["files"])
            count = len(packaged["files"]) + 1
        return dict(status=manifest["status"], files=len(manifest["files"]), entries=count)

    def record_review(self, path):
        # Review is tied to the exact rendered assets and requires no numerical rerun.
        self.verify_output()
        manifest = read_json(self.output / "run_manifest.json")
        summary = read_json(self.output / "summary.json")
        run_id = "review-" + uuid.uuid4().hex[:6]
        staged = self.app / (".run-" + run_id)
        shutil.copytree(self.output, staged, ignore=shutil.ignore_patterns("FIP_6_Monte_Carlo.zip"))
        audit = review_outputs(staged, read_json(path))
        write_json(staged / "visual_review.json", read_json(path))
        manifest["visual"] = audit
        manifest["limitations"] = self.limitations(summary, manifest["editor"], True)
        manifest["status"] = "PARTIAL" if manifest["limitations"] else "PASS"
        with (staged / "HARNESS_LOG.md").open("a", encoding="utf-8") as log:
            log.write(f"\n- Визуальный аудит PASS · {audit['charts']} графиков и "
                      f"{audit['native_documents']} офисных PDF проверены по SHA256.\n")
        self.finalize(staged, manifest)
        self.publish(staged, run_id)
        return self.verify_output()
