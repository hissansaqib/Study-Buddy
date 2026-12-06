import argparse
import json
import sys
from pathlib import Path

from app.db.session import SessionLocal
from app.schemas.curriculum_import import CurriculumImportPackage
from app.services.curriculum_import import CurriculumImportError, import_curriculum


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate and import a Study Buddy curriculum JSON package.")
    parser.add_argument("package_path", type=Path, help="Path to curriculum JSON package.")
    parser.add_argument("--dry-run", action="store_true", help="Validate without writing to the database.")
    args = parser.parse_args(argv)

    raw = json.loads(args.package_path.read_text(encoding="utf-8"))
    pkg = CurriculumImportPackage.model_validate(raw)

    with SessionLocal() as db:
        try:
            summary = import_curriculum(db, pkg, dry_run=args.dry_run)
        except CurriculumImportError as exc:
            print(f"Import rejected: {exc}", file=sys.stderr)
            return 1

    print(
        f"Import {'validated (dry-run)' if summary.dry_run else 'applied'}: "
        f"created={summary.created}, updated={summary.updated}, unchanged={summary.unchanged}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
