"""Output integrity, native preview diagnostics, and portable packaging."""
from collections import Counter
import csv
import json
from pathlib import Path
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile

from ..repositories import sha, write_csv, write_json


def files_below(folder):
    return [p for p in sorted(folder.rglob("*")) if p.is_file()
            and all(not part.startswith(".") and part != "__pycache__"
                    for part in p.relative_to(folder).parts)]


def inventory(folder, excluded=()):
    return {p.relative_to(folder).as_posix(): sha(p) for p in files_below(folder)
            if p.name not in excluded}


def verify_inventory(folder, manifest):
    for name, checksum in manifest.items():
        path = folder / name
        if not path.is_file() or sha(path) != checksum:
            raise RuntimeError(f"Missing file or SHA256 mismatch: {path}")


def office_audit(output):
    import pymupdf
    from docx import Document
    from pptx import Presentation

    rows = []
    docs = sorted([*output.glob("*.docx"), *output.glob("*.pptx")])
    if len(docs) != 3 or sum(p.suffix == ".docx" for p in docs) != 2:
        raise RuntimeError("Two DOCX reports and one PPTX memorandum required.")
    for path in docs:
        with ZipFile(path) as archive:
            if archive.testzip() is not None or "[Content_Types].xml" not in archive.namelist():
                raise RuntimeError(f"Invalid Office structure: {path.name}")
        count = None
        if path.suffix == ".docx":
            document = Document(path)
            a = sum(bool(p.text.strip()) for p in document.paragraphs)
            if not (a and document.tables and document.inline_shapes):
                raise RuntimeError(f"Empty report: {path.name}")
        else:
            deck = Presentation(path)
            count = len(deck.slides)
            if not 5 <= count <= 6 or not all(s.shapes for s in deck.slides):
                raise RuntimeError("Memorandum requires 5–6 populated slides.")
        preview = output / "editor_previews" / (path.stem + ".pdf")
        if not preview.is_file():
            rows.append(dict(file=path.name, native_pdf=None, page_count=count,
                             automatic="PASS", native="NOT_EXECUTED", visual="NOT_EXECUTED"))
            continue
        with pymupdf.open(preview) as pdf:
            if not len(pdf) or (count is not None and count != len(pdf)):
                raise RuntimeError(f"Incorrect native render page count in {preview.name}")
            items = 0
            for page in pdf:
                blocks = page.get_text("blocks")
                if path.suffix == ".docx":
                    body = pymupdf.Rect(0, 53, page.rect.width, page.rect.height - 55)
                    contents = page.get_text(clip=body).strip()
                else:
                    contents = page.get_text().strip()
                if not contents:
                    raise RuntimeError(f"Blank native page detected: {preview.name} page {page.number+1}")
                for block in blocks:
                    if block[6] != 0:
                        continue
                    bounds = pymupdf.Rect(block[:4])
                    if not page.rect.contains(bounds):
                        raise RuntimeError(f"Text exceeds page bounds: {preview.name} page {page.number+1}")
                    items += 1
            rows.append(dict(file=path.name, native_pdf=preview.relative_to(output).as_posix(),
                             pdf_sha256=sha(preview), page_count=len(pdf), text_blocks=items,
                             automatic="PASS", native="PASS", visual="NOT_EXECUTED"))
    write_csv(output / "tables" / "office_audit.csv", rows)
    return rows


def review_outputs(output, review):
    tables = output / "tables"
    expected = {"chart_catalog": ("file", "sha256"), "office_audit": ("native_pdf", "pdf_sha256")}
    rows = {}
    seen = set()
    for name, (path_col, hash_col) in expected.items():
        with (tables / f"{name}.csv").open(encoding="utf-8-sig", newline="") as stream:
            rows[name] = list(csv.DictReader(stream))
        for row in rows[name]:
            if not row[path_col]:
                continue
            path = row[path_col]
            entry = review.get(path)
            if not entry or row[hash_col] != entry["sha256"] or sha(output / path) != entry["sha256"]:
                raise RuntimeError(f"Visual review missing or does not match hash: {path}")
            if entry["status"] != "PASS" or not entry["note"]:
                raise RuntimeError(f"Visual review incomplete: {path}")
            row["visual"] = "PASS"
            row["visual_note"] = entry["note"]
            seen.add(path)
    if seen != set(review):
        raise RuntimeError("Visual review lists unexpected files")
    for table, records in rows.items():
        write_csv(tables / f"{table}.csv", records)
    return dict(reviewed=len(seen), charts=len(rows["chart_catalog"]),
                native_documents=sum(row["visual"] == "PASS" for row in rows["office_audit"]))


def package(app, output, repository, status):
    excluded = {"FIP_6_Monte_Carlo.zip", "package_manifest.json"}
    entries = {}
    for directory in ("src", "tests", "docs", "logs"):
        root = app / directory
        for path in files_below(root):
            entries[path.relative_to(app).as_posix()] = path
    for name in ("main.py", "config.json", "README.md", "requirements.txt"):
        entries[name] = app / name
    for name, path in repository.sources().items():
        if name != "config.json":
            entries[f"data/{name}"] = path
    for path in files_below(output):
        if path.name not in excluded:
            entries[f"output/{path.relative_to(output).as_posix()}"] = path
    manifest = dict(status=status, files={name: sha(path) for name, path in sorted(entries.items())},
                    integrity="CRC32 и SHA256 проверяются после записи",
                    manifest_location="package_manifest.json")
    write_json(output / "package_manifest.json", manifest)
    entries["package_manifest.json"] = output / "package_manifest.json"
    with tempfile.NamedTemporaryFile(dir=output, suffix=".zip", delete=False) as temporary:
        temp = Path(temporary.name)
    try:
        with ZipFile(temp, "w", ZIP_DEFLATED, compresslevel=5) as archive:
            for name, path in sorted(entries.items()):
                archive.write(path, name)
        verify_package(temp, manifest)
        temp.replace(output / "FIP_6_Monte_Carlo.zip")
    finally:
        temp.unlink(missing_ok=True)
    return len(entries)


def verify_package(path, manifest=None):
    import hashlib

    with ZipFile(path) as archive:
        if manifest is None:
            manifest = json.loads(archive.read("package_manifest.json"))
        if archive.testzip() is not None or len(set(archive.namelist())) != len(archive.namelist()):
            raise RuntimeError("ZIP CRC or duplicate-entry error")
        expected = manifest["files"]
        if set(archive.namelist()) != {*expected, "package_manifest.json"}:
            raise RuntimeError("ZIP files do not match package manifest")
        if manifest != json.loads(archive.read("package_manifest.json")):
            raise RuntimeError("ZIP package manifest differs")
        for name, checksum in expected.items():
            with archive.open(name) as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != checksum:
                    raise RuntimeError(f"ZIP SHA256 mismatch: {name}")
    return len(expected) + 1
