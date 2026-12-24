"""UC-1 და UC-2: ძებნა, დაჯავშნა, დადასტურება, გაუქმება."""

import sqlite3
from datetime import datetime, timedelta

import pytest

from studyspace.models import BookingError

TEN = datetime(2026, 3, 2, 10, 0)


def book(service, user, room_id=1, start=TEN, duration=60, attendees=2):
    return service.create(user, room_id, start, duration, attendees, "ჯგუფური პროექტი")


def test_booking_is_stored_and_read_back(booking, users):
    book(booking(), users["nino"])
    upcoming, _ = booking().list_for(users["nino"])
    assert [(r.room_name, r.starts_at, r.status) for r in upcoming] == [("A-101", TEN, "booked")]


@pytest.mark.parametrize("offset, duration", [(0, 60), (-30, 60), (30, 60), (-30, 180), (30, 30)])
def test_overlapping_booking_is_rejected(booking, users, offset, duration):
    book(booking(), users["nino"], duration=90)
    with pytest.raises(BookingError, match="დაკავებულია"):
        book(booking(), users["giorgi"], start=TEN + timedelta(minutes=offset), duration=duration)


def test_back_to_back_bookings_are_allowed(booking, users):
    book(booking(), users["nino"])
    book(booking(), users["giorgi"], start=TEN + timedelta(hours=1))
    book(booking(), users["giorgi"], start=TEN - timedelta(hours=1))


def test_database_itself_rejects_overlap(conn, booking, users):
    book(booking(), users["nino"])
    with pytest.raises(sqlite3.IntegrityError, match="room_overlap"):
        conn.execute(
            "INSERT INTO reservations (room_id, user_id, starts_at, ends_at, attendees, purpose,"
            " created_at) VALUES (1, 2, '2026-03-02T10:30', '2026-03-02T11:30', 1, 'x', 'now')")


@pytest.mark.parametrize("start, duration", [
    (datetime(2026, 3, 2, 8, 0), 60),     # წარსული
    (datetime(2026, 3, 2, 21, 30), 60),   # სცდება დახურვას
    (datetime(2026, 3, 3, 7, 30), 60),    # გახსნამდე
    (datetime(2026, 3, 2, 10, 10), 60),   # ბადის გარეთ
    (datetime(2026, 3, 17, 10, 0), 60),   # 14 დღეზე შორს
    (TEN, 240),                           # ძალიან გრძელი
])
def test_invalid_time_is_rejected(booking, users, start, duration):
    with pytest.raises(BookingError):
        book(booking(), users["nino"], start=start, duration=duration)


@pytest.mark.parametrize("start, duration", [
    (datetime(2026, 3, 2, 21, 0), 60), (datetime(2026, 3, 16, 8, 0), 180), (datetime(2026, 3, 2, 9, 0), 30),
])
def test_boundary_times_are_accepted(booking, users, start, duration):
    assert book(booking(), users["nino"], start=start, duration=duration)


def test_capacity_and_active_limit(booking, users):
    with pytest.raises(BookingError, match="მაქსიმუმ 4"):
        book(booking(), users["nino"], attendees=5)
    book(booking(), users["nino"])
    with pytest.raises(BookingError, match="სხვა ოთახი"):
        book(booking(), users["nino"], room_id=2)
    book(booking(), users["nino"], start=TEN + timedelta(days=1))
    with pytest.raises(BookingError, match="მაქსიმუმ 2"):
        book(booking(), users["nino"], start=TEN + timedelta(days=2))


def test_search_filters_and_suggests_next_free_time(booking, users):
    book(booking(), users["nino"], room_id=3, duration=90)
    results = booking().search(TEN, 60, attendees=10, equipment_ids=[1, 4])
    assert [(r.room.name, r.is_free) for r in results] == [("C-LAB", True), ("A-310", False)]
    assert results[1].next_free == TEN + timedelta(minutes=90)
    assert sum(s["state"] == "busy" for s in results[1].slots) == 3


def test_only_free_hides_occupied_rooms(booking, users):
    book(booking(), users["nino"], room_id=1)
    names = [r.room.name for r in booking().search(TEN, 60, only_free=True)]
    assert "A-101" not in names and "A-204" in names


def test_cancel_frees_the_room_and_only_owner_can_cancel(booking, users):
    reservation_id = book(booking(), users["nino"])
    with pytest.raises(BookingError, match="ვერ მოიძებნა"):
        booking().cancel(users["giorgi"], reservation_id)
    booking().cancel(users["nino"], reservation_id)
    assert book(booking(), users["giorgi"])


def test_cannot_cancel_after_start(booking, users, clock):
    reservation_id = book(booking(), users["nino"])
    clock.now = TEN
    with pytest.raises(BookingError, match="აღარ შეიძლება"):
        booking().cancel(users["nino"], reservation_id)


@pytest.mark.parametrize("minutes, allowed", [(-16, False), (-15, True), (15, True), (16, False)])
def test_check_in_window(booking, users, clock, minutes, allowed):
    reservation_id = book(booking(), users["nino"])
    clock.now = TEN + timedelta(minutes=minutes)
    if allowed:
        booking().check_in(users["nino"], reservation_id)
        assert booking().list_for(users["nino"])[0][0].status == "checked_in"
    else:
        with pytest.raises(BookingError):
            booking().check_in(users["nino"], reservation_id)


def test_no_show_releases_room(booking, users, clock):
    book(booking(), users["nino"], duration=120)
    clock.now = TEN + timedelta(minutes=15)
    assert booking().expire_no_shows() == 0
    clock.now = TEN + timedelta(minutes=16)
    assert booking().expire_no_shows() == 1
    assert booking().list_for(users["nino"])[1][0].status == "no_show"
    assert book(booking(), users["giorgi"], start=TEN + timedelta(minutes=30))


@pytest.mark.parametrize("minutes, seconds, expired", [(15, 40, False), (16, 0, True)])
def test_check_in_and_expiry_agree_on_seconds(booking, users, clock, minutes, seconds, expired):
    """რეგრესია: 15:40-ზე დადასტურებაც იკრძალებოდა და ჯავშანიც უვადოდ რჩებოდა."""
    reservation_id = book(booking(), users["nino"])
    clock.now = TEN + timedelta(minutes=minutes, seconds=seconds)
    assert booking().expire_no_shows() == int(expired)
    if expired:
        with pytest.raises(BookingError):
            booking().check_in(users["nino"], reservation_id)
    else:
        booking().check_in(users["nino"], reservation_id)
