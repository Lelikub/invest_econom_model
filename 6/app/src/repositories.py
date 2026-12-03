"""File IO kept outside the calculators."""
import csv
from dataclasses import fields
import hashlib
import json
from pathlib import Path
from types import MappingProxyType
from typing import get_type_hints

import numpy as np

from .models import (
    Conventions, Correlations, DividendPolicy, Driver, Financing, Operations,
    Pert, PortfolioData, PortfolioMeta, Project, ReserveRules, Settings, Stage,
)


INPUTS = ("portfolio_projects.txt", "risk_drivers_stats.csv", "expert_correlations.csv",
          "financing_and_covenants.txt")


def sha(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                    encoding="utf-8")


def write_csv(path, rows):
    rows = list(rows)
    if not rows:
        raise ValueError(f"No records for {path.name}")
    columns = list(dict.fromkeys(key for row in rows for key in row))
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


def parse_record(cls, obj):
    for name, kind in get_type_hints(cls).items():
        if name not in obj:
            continue
        value = obj[name]
        if kind is float and type(value) not in (int, float):
            raise TypeError(f"{cls.__name__}.{name} must be a number")
        if kind in (int, str, bool) and type(value) is not kind:
            raise TypeError(f"{cls.__name__}.{name} must be {kind.__name__}")
    missing = {f.name for f in fields(cls)} - obj.keys()
    if cls is Stage:
        missing.discard("capex_driver_weights")
    if missing:
        raise ValueError(f"{cls.__name__} missing {sorted(missing)}")
    return cls(**obj)


class DataRepository:
    def __init__(self, app: Path):
        self.app = app
        self.data = app.parent / "data" if (app.parent / "data" / INPUTS[0]).exists() else app / "data"

    def sources(self):
        items = {name: self.data / name for name in INPUTS}
        items["config.json"] = self.app / "config.json"
        doc_roots = (self.data, self.app.parent / "task", self.app.parent.parent / "lectuion")
        for label, pattern in (
            ("assignment.pdf", "*занятию_6*.pdf"),
            ("lecture11.pdf", "*11*.pdf"),
            ("report_template.docx", "*Шаблон*.docx"),
            ("task_prompt.md", "Prompt_FIP_6_Monte_Carlo.md"),
        ):
            for root in doc_roots:
                found = root / label
                if found.is_file():
                    items[label] = found
                    break
                candidates = sorted(root.glob(pattern))
                if candidates:
                    items[label] = candidates[0]
                    break
        return items

    def load(self) -> PortfolioData:
        def read(name):
            return json.loads((self.data / name).read_text(encoding="utf-8-sig"))

        portfolio = read(INPUTS[0])
        meta = portfolio["portfolio_meta"].copy()
        meta["model_conventions"] = parse_record(Conventions, meta["model_conventions"])
        projects = []
        for project in portfolio["projects"]:
            source = project.copy()
            stages = []
            for key in ("stage1", "stage2"):
                stage = source.pop(key)
                if stage is not None:
                    if "capex_driver_weights" in stage:
                        stage["capex_driver_weights"] = MappingProxyType(stage["capex_driver_weights"])
                    stages.append(parse_record(Stage, stage))
            p = source.pop("commissioning_pert_months")
            op = source["operations"]
            op["var_cost_weights"] = MappingProxyType(op["var_cost_weights"])
            source["operations"] = parse_record(Operations, op)
            projects.append(parse_record(Project, dict(source, stages=tuple(stages),
                                                       pert=parse_record(Pert, p) if p else None)))
        debt = read(INPUTS[3])
        finance = debt["spv_debt_structure"].copy()
        finance["dividend_policy"] = parse_record(DividendPolicy, finance["dividend_policy"])
        drivers = []
        with (self.data / INPUTS[1]).open(encoding="utf-8-sig", newline="") as stream:
            for row in csv.DictReader(stream):
                for key in get_type_hints(Driver):
                    if get_type_hints(Driver)[key] is float:
                        row[key] = float(row[key])
                row["truncate_in_mc"] = {"true": True, "false": False}[row["truncate_in_mc"].lower()]
                drivers.append(parse_record(Driver, row))
        with (self.data / INPUTS[2]).open(encoding="utf-8-sig", newline="") as stream:
            header, *rows = list(csv.reader(stream))
        names = tuple(header[1:])
        if header[0] != "driver_id" or tuple(row[0] for row in rows) != names:
            raise ValueError("Correlation CSV row and column order differ")
        matrix = np.array([row[1:] for row in rows], dtype=float)
        matrix.flags.writeable = False
        return PortfolioData(parse_record(PortfolioMeta, meta), tuple(projects), tuple(drivers),
                             Correlations(names, matrix), parse_record(Financing, finance),
                             parse_record(ReserveRules, debt["capex_reserve_instruments"]),
                             parse_record(Settings, json.loads((self.app / "config.json").read_text())))
