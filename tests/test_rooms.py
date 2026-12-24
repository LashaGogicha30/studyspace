"""UC-3: ოთახების მართვა, დახურვა და ანგარიში."""

from datetime import datetime, timedelta

import pytest

from studyspace.models import BookingError

TEN = datetime(2026, 3, 2, 10, 0)


def test_block_without_conflicts_makes_room_unavailable(rooms, booking, users):
    assert rooms().block_room(users["admin"], 1, TEN, TEN + timedelta(hours=2), "რემონტი") == []
    with pytest.raises(BookingError, match="დახურულია"):
        booking().create(users["nino"], 1, TEN, 60, 2, "სემინარი")
    assert not next(r for r in booking().search(TEN, 60) if r.room.id == 1).is_free


def test_block_requires_confirmation_then_cancels_with_reason(rooms, booking, users):
    booking().create(users["nino"], 1, TEN, 60, 2, "სემინარი")
    window = (TEN, TEN + timedelta(hours=2))
    conflicts = rooms().block_room(users["admin"], 1, *window, "რემონტი")
    assert len(conflicts) == 1
    assert booking().list_for(users["nino"])[0], "დადასტურებამდე არაფერი უნდა შეიცვალოს"

    ids = [r.id for r in conflicts]
    assert rooms().block_room(users["admin"], 1, *window, "რემონტი", ids) == []
    cancelled = booking().list_for(users["nino"])[1][0]
    assert (cancelled.status, cancelled.note) == ("cancelled", "ოთახი დაიხურა: რემონტი")


def test_block_asks_again_if_new_booking_appeared(rooms, booking, users):
    booking().create(users["nino"], 1, TEN, 60, 2, "სემინარი")
    window = (TEN, TEN + timedelta(hours=2))
    seen = [r.id for r in rooms().block_room(users["admin"], 1, *window, "რემონტი")]
    booking().create(users["giorgi"], 1, TEN + timedelta(hours=1), 60, 2, "სემინარი")
    assert len(rooms().block_room(users["admin"], 1, *window, "რემონტი", seen)) == 2


def test_reopen_makes_room_available(rooms, booking, users, conn):
    rooms().block_room(users["admin"], 1, TEN, TEN + timedelta(hours=2), "რემონტი")
    rooms().reopen(conn.execute("SELECT id FROM room_blocks").fetchone()["id"])
    assert booking().create(users["nino"], 1, TEN, 60, 2, "სემინარი")


def test_room_name_is_unique_and_equipment_is_saved(rooms):
    room_id = rooms().save_room(None, "D-1", "ახალი კორპუსი", 1, 5, True, [1, 2])
    assert set(rooms().rooms.get(room_id).equipment) == {1, 2}
    with pytest.raises(BookingError, match="უკვე არსებობს"):
        rooms().save_room(None, "D-1", "ახალი კორპუსი", 1, 5, True, [])


def test_usage_report_counts_hours(rooms, booking, users):
    booking().create(users["nino"], 1, TEN, 90, 2, "სემინარი")
    top = rooms().usage_report(days=1)[0]
    assert (top["name"], top["minutes"], top["percent"]) == ("A-101", 90, 11)
