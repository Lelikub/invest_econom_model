"""Read evidence retained by the verified calculation stage."""
import csv

from openpyxl import load_workbook


def csv_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def workbook_inputs(output):
    book = load_workbook(output / "Ground_Truth.xlsx", read_only=True, data_only=True)
    try:
        return {(r[0], r[1]): r[2] for r in book["Inputs"].iter_rows(values_only=True)
                if r[0] and r[1]}
    finally:
        book.close()


def weighted_reconciliation(output):
    rows = [r for r in csv_rows(output / "reconciliation.csv") if r["mode"] == "Weighted"]
    differences = [abs(float(r["deviation"])) for r in rows if r["deviation"]]
    return (sum(r["status"] == "PASS" for r in rows), len(rows), max(differences, default=None))


def conflicting_triples(output, pair):
    rows = csv_rows(output / "tables" / "correlation_triples.csv")
    conflicts = []
    for row in rows:
        if row["valid"] == "True":
            continue
        index = next(j for j in range(3) if row[f"pair_{j}"] == pair)
        conflicts.append(dict(triple=row["triple"], minimum=float(row["eigen_min"]),
                              determinant=float(row["determinant"]),
                              partial=float(row[f"partial_{index}"]),
                              lower=float(row[f"low_{index}"]), upper=float(row[f"high_{index}"])))
    return len(rows), conflicts
