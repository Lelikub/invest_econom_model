"""Child process for native calculation and Office PDF export."""
import json
from pathlib import Path
import sys


def excel(path: Path):
    from win32com.client import DispatchEx

    app = DispatchEx("Excel.Application")
    book = None
    try:
        app.Visible = False
        app.DisplayAlerts = False
        app.EnableEvents = False
        book = app.Workbooks.Open(str(path), UpdateLinks=0, ReadOnly=False)
        app.Calculation = -4105  # xlCalculationAutomatic
        app.CalculateFullRebuild()
        book.Save()
        return {"status": "RECALCULATED", "engine": "Microsoft Excel", "version": str(app.Version)}
    finally:
        if book is not None:
            book.Close(False)
        if app.Workbooks.Count == 0:
            app.Quit()


def documents(folder: Path):
    from win32com.client import DispatchEx

    dest = folder / "editor_previews"
    dest.mkdir(exist_ok=True)
    counts = {}
    word = DispatchEx("Word.Application")
    try:
        word.Visible = False
        word.DisplayAlerts = 0
        for path in sorted(folder.glob("*.docx")):
            doc = word.Documents.Open(str(path), ReadOnly=True, AddToRecentFiles=False, Visible=False)
            try:
                doc.Repaginate()
                counts[path.name] = int(doc.ComputeStatistics(2))  # wdStatisticPages
                doc.ExportAsFixedFormat(str(dest / (path.stem + ".pdf")), 17)
            finally:
                doc.Close(False)
    finally:
        if word.Documents.Count == 0:
            word.Quit()

    ppt = DispatchEx("PowerPoint.Application")
    try:
        for path in sorted(folder.glob("*.pptx")):
            deck = ppt.Presentations.Open(str(path), ReadOnly=True, Untitled=False, WithWindow=False)
            try:
                counts[path.name] = int(deck.Slides.Count)
                deck.SaveAs(str(dest / (path.stem + ".pdf")), 32)  # ppSaveAsPDF
            finally:
                deck.Close()
    finally:
        if ppt.Presentations.Count == 0:
            ppt.Quit()
    return {"status": "OPENED_AND_RENDERED", "page_counts": counts}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    command, path = sys.argv[1:]
    result = {"excel": excel, "documents": documents}[command](Path(path).resolve())
    print(json.dumps(result, ensure_ascii=False))
