"""SQL მოთხოვნები. სხვა ფენებში SQL არ იწერება."""

from .models import Reservation, Room, User, from_db, to_db

ACTIVE = "('booked', 'checked_in')"


class UserRepository:
    """მომხმარებლების წაკითხვა."""

    def __init__(self, conn):
        self.conn = conn

    def get(self, user_id):
        """აბრუნებს მომხმარებელს id-ით ან None-ს."""
        row = self.conn.execute(
            "SELECT id, full_name, email, role FROM users WHERE id = ?", (user_id,)
        ).fetchone()
        return User(**row) if row else None

    def credentials(self, email):
        """აბრუნებს (id, პაროლის ჰეში) წყვილს ელფოსტით ან None-ს."""
        row = self.conn.execute(
            "SELECT id, password_hash FROM users WHERE email = ?", (email,)
        ).fetchone()
        return tuple(row) if row else None


class RoomRepository:
    """ოთახები, აღჭურვილობა და დროებითი დახურვები."""

    def __init__(self, conn):
        self.conn = conn

    def list(self, only_active=False):
        """აბრუნებს ოთახებს აღჭურვილობით, ორი SQL მოთხოვნით (N+1-ის გარეშე)."""
        equipment = {}
        for row in self.conn.execute(
            "SELECT re.room_id, e.id, e.name FROM room_equipment re"
            " JOIN equipment e ON e.id = re.equipment_id ORDER BY e.name"
        ):
            equipment.setdefault(row["room_id"], {})[row["id"]] = row["name"]
        where = "WHERE is_active = 1" if only_active else ""
        return [
            Room(
                id=r["id"], name=r["name"], building=r["building"], floor=r["floor"],
                capacity=r["capacity"], is_active=bool(r["is_active"]),
                equipment=equipment.get(r["id"], {}),
            )
            for r in self.conn.execute(f"SELECT * FROM rooms {where} ORDER BY capacity, name")
        ]

    def get(self, room_id):
        """აბრუნებს ერთ ოთახს ან None-ს."""
        return next((r for r in self.list() if r.id == room_id), None)

    def list_equipment(self):
        """აბრუნებს აღჭურვილობის სრულ ცნობარს."""
        return self.conn.execute("SELECT id, name FROM equipment ORDER BY name").fetchall()

    def save(self, room_id, name, building, floor, capacity, is_active, equipment_ids):
        """ქმნის (room_id=None) ან ანახლებს ოთახს და აბრუნებს მის id-ს."""
        values = (name, building, floor, capacity, int(is_active))
        if room_id is None:
            room_id = self.conn.execute(
                "INSERT INTO rooms (name, building, floor, capacity, is_active)"
                " VALUES (?, ?, ?, ?, ?)", values
            ).lastrowid
        else:
            self.conn.execute(
                "UPDATE rooms SET name = ?, building = ?, floor = ?, capacity = ?, is_active = ?"
                " WHERE id = ?", (*values, room_id)
            )
            self.conn.execute("DELETE FROM room_equipment WHERE room_id = ?", (room_id,))
        self.conn.executemany(
            "INSERT INTO room_equipment (room_id, equipment_id) VALUES (?, ?)",
            [(room_id, e) for e in equipment_ids],
        )
        return room_id

    def blocks_between(self, start, end):
        """აბრუნებს დახურვებს, რომლებიც მითითებულ შუალედს კვეთს."""
        return self.conn.execute(
            "SELECT * FROM room_blocks WHERE starts_at < ? AND ends_at > ?",
            (to_db(end), to_db(start)),
        ).fetchall()

    def upcoming_blocks(self, now):
        """აბრუნებს მიმდინარე და მომავალ დახურვებს ოთახის სახელით."""
        return [
            {**row, "starts_at": from_db(row["starts_at"]), "ends_at": from_db(row["ends_at"])}
            for row in self.conn.execute(
                "SELECT b.*, r.name AS room_name FROM room_blocks b JOIN rooms r ON r.id = b.room_id"
                " WHERE b.ends_at > ? ORDER BY b.starts_at", (to_db(now),)
            )
        ]

    def add_block(self, room_id, start, end, reason, admin_id):
        """ინახავს ოთახის დახურვას."""
        self.conn.execute(
            "INSERT INTO room_blocks (room_id, starts_at, ends_at, reason, created_by)"
            " VALUES (?, ?, ?, ?, ?)", (room_id, to_db(start), to_db(end), reason, admin_id)
        )

    def delete_block(self, block_id):
        """შლის დახურვას, ანუ ოთახს ისევ ხელმისაწვდომს ხდის."""
        self.conn.execute("DELETE FROM room_blocks WHERE id = ?", (block_id,))


class ReservationRepository:
    """ჯავშნები და მათი ისტორია."""

    SELECT = (
        "SELECT v.id, v.room_id, v.user_id, v.starts_at, v.ends_at, v.attendees, v.purpose,"
        " v.status, r.name AS room_name, u.full_name AS user_name,"
        " COALESCE((SELECT e.note FROM reservation_events e WHERE e.reservation_id = v.id"
        " ORDER BY e.id DESC LIMIT 1), '') AS note"
        " FROM reservations v JOIN rooms r ON r.id = v.room_id JOIN users u ON u.id = v.user_id "
    )

    def __init__(self, conn):
        self.conn = conn

    def _query(self, clause, params):
        return [
            Reservation(**{**row, "starts_at": from_db(row["starts_at"]),
                           "ends_at": from_db(row["ends_at"])})
            for row in self.conn.execute(self.SELECT + clause, params)
        ]

    def get(self, reservation_id):
        """აბრუნებს ჯავშანს id-ით ან None-ს."""
        return next(iter(self._query("WHERE v.id = ?", (reservation_id,))), None)

    def for_user(self, user_id, limit=50):
        """აბრუნებს მომხმარებლის ბოლო ჯავშნებს, უახლესიდან."""
        return self._query("WHERE v.user_id = ? ORDER BY v.starts_at DESC LIMIT ?", (user_id, limit))

    def active_in_room(self, room_id, start, end):
        """აბრუნებს ოთახის აქტიურ ჯავშნებს, რომლებიც შუალედს კვეთს."""
        return self._query(
            f"WHERE v.room_id = ? AND v.status IN {ACTIVE} AND v.starts_at < ? AND v.ends_at > ?"
            " ORDER BY v.starts_at", (room_id, to_db(end), to_db(start))
        )

    def busy_between(self, start, end):
        """აბრუნებს ყველა ოთახის დაკავებულ შუალედებს ერთი მსუბუქი მოთხოვნით."""
        # ჯავშანი ერთ დღეში ეტევა, ამიტომ starts_at ორივე მხრიდან იზღუდება და ინდექსი მუშაობს
        return self.conn.execute(
            f"SELECT room_id, starts_at, ends_at FROM reservations WHERE status IN {ACTIVE}"
            " AND starts_at >= ? AND starts_at < ?", (to_db(start), to_db(end))
        ).fetchall()

    def active_for_user(self, user_id, now):
        """აბრუნებს მომხმარებლის ჯერ დაუსრულებელ აქტიურ ჯავშნებს."""
        return self._query(
            f"WHERE v.user_id = ? AND v.status IN {ACTIVE} AND v.ends_at > ?", (user_id, to_db(now))
        )

    def overdue(self, deadline):
        """აბრუნებს დაუდასტურებელ ჯავშნებს, რომელთა დაწყებაც deadline-ზე ადრეა."""
        return self._query("WHERE v.status = 'booked' AND v.starts_at < ?", (to_db(deadline),))

    def add(self, room_id, user_id, start, end, attendees, purpose, now):
        """ინახავს ახალ ჯავშანს ისტორიის პირველ ჩანაწერთან ერთად."""
        reservation_id = self.conn.execute(
            "INSERT INTO reservations (room_id, user_id, starts_at, ends_at, attendees, purpose,"
            " created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (room_id, user_id, to_db(start), to_db(end), attendees, purpose, to_db(now)),
        ).lastrowid
        self._log(reservation_id, "booked", user_id, "", now)
        return reservation_id

    def set_status(self, reservation_id, status, actor_id, note, now):
        """ცვლის სტატუსს და ცვლილებას ისტორიაში წერს."""
        self.conn.execute(
            "UPDATE reservations SET status = ? WHERE id = ?", (status, reservation_id)
        )
        self._log(reservation_id, status, actor_id, note, now)

    def _log(self, reservation_id, status, actor_id, note, now):
        self.conn.execute(
            "INSERT INTO reservation_events (reservation_id, status, actor_id, note, created_at)"
            " VALUES (?, ?, ?, ?, ?)", (reservation_id, status, actor_id, note, to_db(now))
        )

    def usage(self, start, end):
        """აბრუნებს ოთახების დატვირთვას: ჯავშნები, გამოუცხადებლობა და დაკავებული წუთები."""
        return self.conn.execute(
            "SELECT r.name, r.capacity, COUNT(v.id) AS total,"
            " COALESCE(SUM(v.status = 'no_show'), 0) AS no_shows,"
            " COALESCE(SUM(v.status = 'cancelled'), 0) AS cancelled,"
            " COALESCE(SUM(CASE WHEN v.status IN ('booked', 'checked_in') THEN"
            " ROUND((julianday(v.ends_at) - julianday(v.starts_at)) * 1440) END), 0) AS minutes"
            " FROM rooms r LEFT JOIN reservations v ON v.room_id = r.id"
            " AND v.starts_at >= ? AND v.starts_at < ?"
            " GROUP BY r.id ORDER BY minutes DESC, r.name", (to_db(start), to_db(end))
        ).fetchall()
