"""Run every query in sql/ against the SQLite database and save the answers.

Needs etl.py and analysis.py to have run first.
Run from the repo root:  python src/run_queries.py
"""
import sqlite3

import pandas as pd

from config import DB_PATH, ROOT

SQL_DIR = ROOT / "sql"


def main():
    parts = []
    with sqlite3.connect(DB_PATH) as con:
        for path in sorted(SQL_DIR.glob("*.sql")):
            result = pd.read_sql_query(path.read_text(encoding="utf-8"), con)
            parts.append(f"{path.name}\n\n{result.to_string(index=False)}\n")
    text = "\n".join(parts)
    (SQL_DIR / "results.txt").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
