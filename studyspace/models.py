"""დომენის კლასები და ჯავშნის წესების კონსტანტები."""

from dataclasses import dataclass
from datetime import datetime, time, timedelta

OPENS_AT = time(8, 0)
CLOSES_AT = time(22, 0)
SLOT_MINUTES = 30
DURATIONS = (30, 60, 90, 120, 150, 180)
MAX_DAYS_AHEAD = 14
MAX_ACTIVE_RESERVATIONS = 2
CHECK_IN_WINDOW = timedelta(minutes=15)

STATUS_LABELS = {
    "booked": "დაჯავშნილი",
    "checked_in": "დადასტურებული",
    "cancelled": "გაუქმებული",
    "no_show": "არ გამოცხადდა",
}


class BookingError(Exception):
    """წესის დარღვევა, რომლის ტექსტიც მომხმარებელს პირდაპირ ეჩვენება."""


def to_db(moment):
    """გარდაქმნის datetime-ს ბაზის ფორმატში (წუთის სიზუსტით)."""
    return moment.strftime("%Y-%m-%dT%H:%M")


def from_db(text):
    """გარდაქმნის ბაზაში შენახულ დროს datetime-ად."""
    return datetime.strptime(text, "%Y-%m-%dT%H:%M")


@dataclass(frozen=True)
class User:
    """სისტემის მომხმარებელი: სტუდენტი ან ადმინისტრატორი."""

    id: int
    full_name: str
    email: str
    role: str

    @property
    def is_admin(self):
        """აბრუნებს True-ს ადმინისტრატორისთვის."""
        return self.role == "admin"


@dataclass(frozen=True)
class Room:
    """სასწავლო ოთახი თავისი აღჭურვილობით ({id: სახელი})."""

    id: int
    name: str
    building: str
    floor: int
    capacity: int
    is_active: bool
    equipment: dict


@dataclass(frozen=True)
class Reservation:
    """ერთი ჯავშანი და მასზე მოქმედი დროის წესები."""

    id: int
    room_id: int
    user_id: int
    starts_at: datetime
    ends_at: datetime
    attendees: int
    purpose: str
    status: str
    room_name: str = ""
    user_name: str = ""
    note: str = ""

    @property
    def status_label(self):
        """სტატუსის ქართული დასახელება."""
        return STATUS_LABELS[self.status]

    def can_cancel(self, now):
        """გაუქმება შესაძლებელია მხოლოდ დაწყებამდე."""
        return self.status == "booked" and now < self.starts_at

    def can_check_in(self, now):
        """მისვლის დადასტურება შესაძლებელია დაწყებამდე და დაწყებიდან 15 წუთის ფარგლებში."""
        return (
            self.status == "booked"
            and self.starts_at - CHECK_IN_WINDOW <= now <= self.starts_at + CHECK_IN_WINDOW
        )


@dataclass(frozen=True)
class RoomAvailability:
    """ძებნის ერთი შედეგი: ოთახი, თავისუფალია თუ არა და დღის განრიგი."""

    room: Room
    is_free: bool
    slots: list
    next_free: datetime | None
