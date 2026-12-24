"""ბაზის შექმნა ბრძანებით და საცდელი მონაცემები."""

from studyspace import create_app
from studyspace.db import connect


def test_init_db_creates_schema_and_demo_data(tmp_path, clock):
    path = tmp_path / "data" / "app.db"
    app = create_app({"DATABASE": str(path), "NOW": clock, "SECRET_KEY": "test"})
    # რეგრესია: cp1252 Windows-ის კონსოლის კოდირებაა
    assert app.test_cli_runner(charset="cp1252").invoke(args=["init-db"]).exit_code == 0

    conn = connect(path)
    counts = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
              for t in ("users", "rooms", "equipment", "reservations")}
    assert counts["users"] == 5 and counts["rooms"] == 7 and counts["reservations"] > 100
    conn.execute("DELETE FROM reservations")
    conn.close()

    # --if-missing არსებულ მონაცემებს არ ეხება
    app.test_cli_runner().invoke(args=["init-db", "--if-missing"])
    conn = connect(path)
    assert conn.execute("SELECT COUNT(*) FROM reservations").fetchone()[0] == 0
    conn.close()
