import duckdb
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATABASE_PATH = PROJECT_ROOT / "zippto.duckdb"
SQL_PATH = PROJECT_ROOT / "src" / "business_analysis.sql"
OUTPUT_DIR = PROJECT_ROOT / "outputs" / "sql_results"


def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    sql_script = SQL_PATH.read_text(encoding="utf-8")

    con = duckdb.connect(str(DATABASE_PATH))

    try:
        # Execute each statement separately so we can capture every query result.
        statements = [
            statement.strip()
            for statement in sql_script.split(";")
            if statement.strip()
        ]

        query_number = 0

        for statement in statements:
            # CREATE VIEW statements set up the data sources; they do not
            # produce business-analysis result tables.
            if "CREATE OR REPLACE VIEW" in statement.upper():
                con.execute(statement)
                continue

            query_number += 1
            result = con.execute(statement)
            df = result.df()

            output_path = OUTPUT_DIR / f"q{query_number:02d}_result.csv"
            df.to_csv(output_path, index=False)

            print(f"\n{'=' * 65}")
            print(f"QUERY {query_number}")
            print(f"Saved: {output_path.relative_to(PROJECT_ROOT)}")
            print(df.to_string(index=False))

        print(f"\nCompleted {query_number} analysis queries.")
        print(f"Results directory: {OUTPUT_DIR.relative_to(PROJECT_ROOT)}")

    finally:
        con.close()


if __name__ == "__main__":
    main()
