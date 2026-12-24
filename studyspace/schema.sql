-- StudySpace: მონაცემთა ბაზის სქემა (SQLite 3)
-- დრო ინახება ტექსტად, ფორმატით YYYY-MM-DDTHH:MM (თბილისის დრო),
-- ამიტომ ტექსტური შედარება ქრონოლოგიურ შედარებას ემთხვევა.

CREATE TABLE users (
    id            INTEGER PRIMARY KEY,
    full_name     TEXT NOT NULL,
    email         TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    role          TEXT NOT NULL CHECK (role IN ('student', 'admin'))
);

CREATE TABLE rooms (
    id        INTEGER PRIMARY KEY,
    name      TEXT NOT NULL UNIQUE,
    building  TEXT NOT NULL,
    floor     INTEGER NOT NULL,
    capacity  INTEGER NOT NULL CHECK (capacity BETWEEN 1 AND 100),
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1))
);

CREATE TABLE equipment (
    id   INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
);

-- M:N კავშირი ოთახსა და აღჭურვილობას შორის
CREATE TABLE room_equipment (
    room_id      INTEGER NOT NULL REFERENCES rooms (id) ON DELETE CASCADE,
    equipment_id INTEGER NOT NULL REFERENCES equipment (id) ON DELETE CASCADE,
    PRIMARY KEY (room_id, equipment_id)
);

CREATE TABLE reservations (
    id         INTEGER PRIMARY KEY,
    room_id    INTEGER NOT NULL REFERENCES rooms (id),
    user_id    INTEGER NOT NULL REFERENCES users (id),
    starts_at  TEXT NOT NULL,
    ends_at    TEXT NOT NULL,
    attendees  INTEGER NOT NULL CHECK (attendees >= 1),
    purpose    TEXT NOT NULL,
    status     TEXT NOT NULL DEFAULT 'booked'
               CHECK (status IN ('booked', 'checked_in', 'cancelled', 'no_show')),
    created_at TEXT NOT NULL,
    CHECK (starts_at < ends_at)
);

-- ოთახის დროებითი დახურვა (რემონტი, ღონისძიება)
CREATE TABLE room_blocks (
    id         INTEGER PRIMARY KEY,
    room_id    INTEGER NOT NULL REFERENCES rooms (id),
    starts_at  TEXT NOT NULL,
    ends_at    TEXT NOT NULL,
    reason     TEXT NOT NULL,
    created_by INTEGER NOT NULL REFERENCES users (id),
    CHECK (starts_at < ends_at)
);

-- ჯავშნის სტატუსის ცვლილებების ისტორია; actor_id = NULL ნიშნავს სისტემას
CREATE TABLE reservation_events (
    id             INTEGER PRIMARY KEY,
    reservation_id INTEGER NOT NULL REFERENCES reservations (id) ON DELETE CASCADE,
    status         TEXT NOT NULL,
    actor_id       INTEGER REFERENCES users (id),
    note           TEXT NOT NULL DEFAULT '',
    created_at     TEXT NOT NULL
);

CREATE INDEX idx_reservations_room_time ON reservations (room_id, starts_at);
CREATE INDEX idx_reservations_time ON reservations (starts_at);
CREATE INDEX idx_reservations_user ON reservations (user_id, starts_at);
CREATE INDEX idx_blocks_room_time ON room_blocks (room_id, starts_at);
CREATE INDEX idx_events_reservation ON reservation_events (reservation_id);

-- ორმაგი ჯავშნის აკრძალვა თავად ბაზაში (იხ. ADR-002)
CREATE TRIGGER trg_reservation_insert_guard
BEFORE INSERT ON reservations
WHEN NEW.status IN ('booked', 'checked_in')
BEGIN
    SELECT RAISE(ABORT, 'room_overlap') WHERE EXISTS (
        SELECT 1 FROM reservations r
        WHERE r.room_id = NEW.room_id AND r.status IN ('booked', 'checked_in')
          AND r.starts_at < NEW.ends_at AND r.ends_at > NEW.starts_at);
    SELECT RAISE(ABORT, 'room_blocked') WHERE EXISTS (
        SELECT 1 FROM room_blocks b
        WHERE b.room_id = NEW.room_id
          AND b.starts_at < NEW.ends_at AND b.ends_at > NEW.starts_at);
END;

CREATE TRIGGER trg_reservation_update_guard
BEFORE UPDATE OF room_id, starts_at, ends_at, status ON reservations
WHEN NEW.status IN ('booked', 'checked_in')
BEGIN
    SELECT RAISE(ABORT, 'room_overlap') WHERE EXISTS (
        SELECT 1 FROM reservations r
        WHERE r.room_id = NEW.room_id AND r.id <> NEW.id
          AND r.status IN ('booked', 'checked_in')
          AND r.starts_at < NEW.ends_at AND r.ends_at > NEW.starts_at);
END;
