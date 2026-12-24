"""საცდელი მონაცემები: თარიღები გაშვების დღის მიმართ ითვლება, ამიტომ ბაზა ყოველთვის „ცოცხალია“."""

import random
from datetime import datetime, timedelta

from werkzeug.security import generate_password_hash

from .db import connect, create_schema, transaction
from .models import to_db

# მხოლოდ სადემონსტრაციო ანგარიშები
USERS = [
    ("ნინო ბერიძე", "nino@studyspace.test", "student", "student-demo"),
    ("გიორგი მაისურაძე", "giorgi@studyspace.test", "student", "student-demo"),
    ("მარიამ კაპანაძე", "mariam@studyspace.test", "student", "student-demo"),
    ("ლუკა ლომიძე", "luka@studyspace.test", "student", "student-demo"),
    ("ანა გელაშვილი", "admin@studyspace.test", "admin", "admin-demo"),
]
EQUIPMENT = ["პროექტორი", "დაფა", "კომპიუტერი", "ვიდეოკონფერენცია"]
ROOMS = [
    ("A-101", "მთავარი კორპუსი", 1, 4, [2]),
    ("A-204", "მთავარი კორპუსი", 2, 6, [2, 3]),
    ("A-310", "მთავარი კორპუსი", 3, 12, [1, 2, 4]),
    ("B-015", "ბიბლიოთეკა", 0, 2, []),
    ("B-112", "ბიბლიოთეკა", 1, 4, [2, 3]),
    ("B-220", "ბიბლიოთეკა", 2, 8, [1, 2]),
    ("C-LAB", "ტექნოლოგიების ცენტრი", 1, 20, [1, 2, 3, 4]),
]
PURPOSES = ["ჯგუფური პროექტი", "გამოცდისთვის მზადება", "პრეზენტაციის რეპეტიცია", "სემინარი"]


def rebuild(path, now):
    """შლის ძველ ბაზას და ქმნის ახალს სქემითა და საცდელი მონაცემებით."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    conn = connect(path)
    try:
        create_schema(conn)
        with transaction(conn):
            insert_reference_data(conn)
            insert_reservations(conn, now)
    finally:
        conn.close()


def insert_reference_data(conn):
    """ამატებს მომხმარებლებს, აღჭურვილობასა და ოთახებს."""
    conn.executemany(
        "INSERT INTO users (full_name, email, role, password_hash) VALUES (?, ?, ?, ?)",
        [(n, e, r, generate_password_hash(p)) for n, e, r, p in USERS])
    conn.executemany("INSERT INTO equipment (name) VALUES (?)", [(n,) for n in EQUIPMENT])
    for name, building, floor, capacity, equipment in ROOMS:
        room_id = conn.execute(
            "INSERT INTO rooms (name, building, floor, capacity) VALUES (?, ?, ?, ?)",
            (name, building, floor, capacity)).lastrowid
        conn.executemany(
            "INSERT INTO room_equipment VALUES (?, ?)", [(room_id, e) for e in equipment])


def insert_reservations(conn, now):
    """ამატებს წარსულ ჯავშნებს ანგარიშისთვის და რამდენიმე მომავალს კონფლიქტების საჩვენებლად."""
    rng = random.Random(7)
    today = datetime(now.year, now.month, now.day)
    for day in range(-28, 0):
        for room_id in range(1, len(ROOMS) + 1):
            for hour in (9, 11, 13, 15, 17, 19):
                if rng.random() < 0.2 + 0.07 * (room_id % 5):
                    status = rng.choices(["checked_in", "no_show", "cancelled"], [82, 10, 8])[0]
                    _add(conn, room_id, rng.randint(2, 4), today + timedelta(days=day, hours=hour),
                         rng.choice([60, 90, 120]), rng.choice(PURPOSES), status)
    for day, room_id, user_id, hour, minutes in [
        (1, 1, 2, 10, 120), (1, 3, 3, 12, 90), (1, 6, 4, 10, 60),
        (2, 2, 2, 14, 120), (2, 3, 4, 10, 180), (3, 7, 3, 16, 120),
    ]:
        _add(conn, room_id, user_id, today + timedelta(days=day, hours=hour), minutes,
             PURPOSES[day % len(PURPOSES)], "booked")


def _add(conn, room_id, user_id, start, minutes, purpose, status):
    created = to_db(start - timedelta(days=1))
    reservation_id = conn.execute(
        "INSERT INTO reservations (room_id, user_id, starts_at, ends_at, attendees, purpose,"
        " status, created_at) VALUES (?, ?, ?, ?, 2, ?, ?, ?)",
        (room_id, user_id, to_db(start), to_db(start + timedelta(minutes=minutes)), purpose,
         status, created)).lastrowid
    conn.execute(
        "INSERT INTO reservation_events (reservation_id, status, actor_id, created_at)"
        " VALUES (?, 'booked', ?, ?)", (reservation_id, user_id, created))
    if status != "booked":
        actor = None if status == "no_show" else user_id
        conn.execute(
            "INSERT INTO reservation_events (reservation_id, status, actor_id, created_at)"
            " VALUES (?, ?, ?, ?)", (reservation_id, status, actor, to_db(start)))
