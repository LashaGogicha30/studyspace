"""გაზომვადი არაფუნქციური მოთხოვნები (იხ. docs/01-requirements.md)."""

import random
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from threading import Barrier

import pytest

from studyspace.db import connect, transaction
from studyspace.models import BookingError, User, to_db
from studyspace.services import ReservationService

TEN = datetime(2026, 3, 2, 10, 0)


@pytest.mark.nfr
def test_nfr1_search_p95_under_300_ms_with_10000_reservations(browser, conn):
    rng = random.Random(1)
    with transaction(conn):
        conn.executemany(
            "INSERT INTO rooms (name, building, floor, capacity) VALUES (?, 'T', 1, 4)",
            [(f"T-{i}",) for i in range(43)])
        rows = [(room, rng.randint(1, 4), to_db(TEN + timedelta(days=d, hours=h - 10)),
                 to_db(TEN + timedelta(days=d, hours=h - 9)))
                for room in range(1, 51) for d in range(-14, 15) for h in range(12, 19)]
        conn.executemany(
            "INSERT INTO reservations (room_id, user_id, starts_at, ends_at, attendees, purpose,"
            " status, created_at) VALUES (?, ?, ?, ?, 1, 'x', 'checked_in', '-')", rows)
    assert len(rows) >= 10_000
    browser.login("nino")
    timings = []
    for _ in range(40):
        begin = time.perf_counter()
        assert browser.get("/rooms?day=2026-03-05&time=12:00&duration=60").status_code == 200
        timings.append(time.perf_counter() - begin)
    p95 = sorted(timings)[37]
    print(f"\nNFR-1: reservations={len(rows)}, p95={p95 * 1000:.0f} ms")
    assert p95 < 0.3


@pytest.mark.nfr
def test_nfr2_twenty_parallel_requests_create_exactly_one_booking(db_path, conn):
    conn.executemany(
        "INSERT INTO users (id, full_name, email, role, password_hash) VALUES (?, 'T', ?, 'student', '-')",
        [(100 + i, f"t{i}@x.test") for i in range(20)])
    barrier = Barrier(20)

    def attempt(i):
        own = connect(db_path)
        try:
            barrier.wait()
            ReservationService(own, datetime(2026, 3, 2, 9, 0)).create(
                User(100 + i, "T", "", "student"), 1, TEN, 60, 1, "პარალელური")
            return True
        except BookingError:
            return False
        finally:
            own.close()

    with ThreadPoolExecutor(20) as pool:
        results = list(pool.map(attempt, range(20)))
    assert results.count(True) == 1
    assert conn.execute("SELECT COUNT(*) FROM reservations").fetchone()[0] == 1


@pytest.mark.nfr
def test_nfr3_passwords_are_stored_as_salted_scrypt_hashes(conn):
    hashes = [r["password_hash"] for r in conn.execute("SELECT password_hash FROM users")]
    assert all(h.startswith("scrypt:") for h in hashes)
    assert len(set(hashes)) == len(hashes)  # ერთნაირ პაროლებს სხვადასხვა მარილი აქვს
