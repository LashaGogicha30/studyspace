"""ბიზნეს-წესები: ძებნა, დაჯავშნა, დადასტურება, გაუქმება და ოთახების მართვა."""

import sqlite3
from datetime import datetime, timedelta

from werkzeug.security import check_password_hash, generate_password_hash

from .db import transaction
from .models import (
    CHECK_IN_WINDOW, CLOSES_AT, DURATIONS, MAX_ACTIVE_RESERVATIONS, MAX_DAYS_AHEAD, OPENS_AT,
    SLOT_MINUTES, BookingError, RoomAvailability, from_db,
)
from .repositories import ReservationRepository, RoomRepository, UserRepository

SLOT = timedelta(minutes=SLOT_MINUTES)
_DUMMY_HASH = generate_password_hash("not-a-real-password")


def floor_minute(moment):
    """ჩამოჭრის წამებს: ყველა წესი წუთის სიზუსტით მოქმედებს, ისევე როგორც ბაზა."""
    return moment.replace(second=0, microsecond=0)


def opening_hours(day):
    """აბრუნებს მოცემული დღის გახსნისა და დახურვის დროს."""
    return datetime.combine(day, OPENS_AT), datetime.combine(day, CLOSES_AT)


def next_slot(now):
    """აბრუნებს უახლოეს მომავალ დასაწყისს 30-წუთიან ბადეზე, სამუშაო საათებში."""
    base = now.replace(minute=0, second=0, microsecond=0)
    while base < now:
        base += SLOT
    opens, closes = opening_hours(base.date())
    if base >= closes:
        return opens + timedelta(days=1)
    return max(base, opens)


class AuthService:
    """მომხმარებლის ავთენტიკაცია."""

    def __init__(self, conn):
        self.users = UserRepository(conn)

    def login(self, email, password):
        """აბრუნებს მომხმარებელს სწორი მონაცემებისას, სხვა შემთხვევაში BookingError-ს ისვრის."""
        user_id, password_hash = self.users.credentials(email.strip()) or (None, _DUMMY_HASH)
        # ჰეში უცნობი ელფოსტისთვისაც მოწმდება, რომ პასუხის დრომ ანგარიშის არსებობა არ გაამჟღავნოს
        if not check_password_hash(password_hash, password) or user_id is None:
            raise BookingError("ელფოსტა ან პაროლი არასწორია.")
        return self.users.get(user_id)


class ReservationService:
    """სტუდენტის სცენარები: ძებნა, დაჯავშნა, მისვლის დადასტურება, გაუქმება."""

    def __init__(self, conn, now):
        self.conn = conn
        self.now = floor_minute(now)
        self.rooms = RoomRepository(conn)
        self.reservations = ReservationRepository(conn)

    def search(self, start, duration, attendees=1, equipment_ids=(), only_free=False):
        """პოულობს შესაფერის ოთახებს და თითოეულისთვის დღის განრიგს აბრუნებს.

        თავისუფალი ოთახები სიაში პირველია; დაკავებულს უახლოესი თავისუფალი დრო ახლავს.
        only_free=True დაკავებულ ოთახებს საერთოდ არ აბრუნებს.
        """
        end = self._validate_time(start, duration)
        opens, closes = opening_hours(start.date())
        busy = {}
        for row in self.reservations.busy_between(opens, closes):
            busy.setdefault(row["room_id"], []).append(
                (from_db(row["starts_at"]), from_db(row["ends_at"]), "busy"))
        for row in self.rooms.blocks_between(opens, closes):
            busy.setdefault(row["room_id"], []).append(
                (from_db(row["starts_at"]), from_db(row["ends_at"]), "blocked"))

        wanted = set(equipment_ids)
        results = []
        for room in self.rooms.list(only_active=True):
            if room.capacity < attendees or not wanted <= room.equipment.keys():
                continue
            taken = busy.get(room.id, [])
            is_free = not self._overlaps(taken, start, end)
            if only_free and not is_free:
                continue
            results.append(RoomAvailability(
                room=room, is_free=is_free,
                slots=self._slots(taken, opens, closes, start, end),
                next_free=None if is_free else self._next_free(taken, start, end - start, closes),
            ))
        return sorted(results, key=lambda r: not r.is_free)

    def create(self, user, room_id, start, duration, attendees, purpose):
        """ქმნის ჯავშანს ერთ ტრანზაქციაში და აბრუნებს მის id-ს."""
        end = self._validate_time(start, duration)
        purpose = purpose.strip()
        if not 3 <= len(purpose) <= 120:
            raise BookingError("მიუთითეთ მიზანი (3-დან 120 სიმბოლომდე).")
        try:
            with transaction(self.conn):
                room = self.rooms.get(room_id)
                if room is None or not room.is_active:
                    raise BookingError("ოთახი ვერ მოიძებნა ან აღარ გამოიყენება.")
                if not 1 <= attendees <= room.capacity:
                    raise BookingError(f"ამ ოთახში მაქსიმუმ {room.capacity} ადამიანი ეტევა.")
                active = self.reservations.active_for_user(user.id, self.now)
                if any(r.starts_at < end and r.ends_at > start for r in active):
                    raise BookingError("ამ დროს სხვა ოთახი უკვე დაჯავშნილი გაქვთ.")
                if len(active) >= MAX_ACTIVE_RESERVATIONS:
                    raise BookingError(
                        f"ერთდროულად მაქსიმუმ {MAX_ACTIVE_RESERVATIONS} აქტიური ჯავშანი შეგიძლიათ.")
                return self.reservations.add(
                    room_id, user.id, start, end, attendees, purpose, self.now)
        except sqlite3.IntegrityError as error:
            # საბოლოო სიტყვა ბაზის ტრიგერს აქვს
            if "room_overlap" in str(error):
                raise BookingError("ეს დრო უკვე დაკავებულია. აირჩიეთ სხვა დრო ან ოთახი.") from error
            if "room_blocked" in str(error):
                raise BookingError("ოთახი ამ დროს დროებით დახურულია.") from error
            raise

    def list_for(self, user):
        """აბრუნებს მომხმარებლის ჯავშნებს ორ სიად: (მომავალი, ისტორია)."""
        items = self.reservations.for_user(user.id)
        upcoming = [r for r in items if r.status in ("booked", "checked_in") and r.ends_at > self.now]
        history = [r for r in items if r not in upcoming]
        return upcoming[::-1], history

    def cancel(self, user, reservation_id):
        """აუქმებს მომხმარებლის საკუთარ, ჯერ დაუწყებელ ჯავშანს."""
        with transaction(self.conn):
            reservation = self._own(user, reservation_id)
            if not reservation.can_cancel(self.now):
                raise BookingError("ამ ჯავშნის გაუქმება აღარ შეიძლება.")
            self.reservations.set_status(
                reservation.id, "cancelled", user.id, "გააუქმა სტუდენტმა", self.now)

    def check_in(self, user, reservation_id):
        """ადასტურებს მისვლას დაწყებამდე ან დაწყებიდან 15 წუთის ფარგლებში."""
        with transaction(self.conn):
            reservation = self._own(user, reservation_id)
            if not reservation.can_check_in(self.now):
                raise BookingError(
                    "მისვლის დადასტურება შეიძლება დაწყებამდე 15 წუთით ადრე და დაწყებიდან 15 წუთში.")
            self.reservations.set_status(reservation.id, "checked_in", user.id, "", self.now)

    def expire_no_shows(self):
        """ათავისუფლებს ოთახებს, სადაც 15 წუთში მისვლა არავინ დაადასტურა; აბრუნებს რაოდენობას."""
        deadline = self.now - CHECK_IN_WINDOW
        if not self.reservations.overdue(deadline):
            return 0
        with transaction(self.conn):
            overdue = self.reservations.overdue(deadline)
            for reservation in overdue:
                self.reservations.set_status(
                    reservation.id, "no_show", None, "მისვლა დროულად არ დადასტურდა", self.now)
        return len(overdue)

    def _own(self, user, reservation_id):
        reservation = self.reservations.get(reservation_id)
        if reservation is None or reservation.user_id != user.id:
            raise BookingError("ჯავშანი ვერ მოიძებნა.")
        return reservation

    def _validate_time(self, start, duration):
        if duration not in DURATIONS:
            raise BookingError("ხანგრძლივობა უნდა იყოს 30 წუთიდან 3 საათამდე.")
        end = start + timedelta(minutes=duration)
        opens, closes = opening_hours(start.date())
        if start.minute % SLOT_MINUTES or start.second or start < opens or end > closes:
            raise BookingError("ოთახები მუშაობს 08:00-დან 22:00-მდე, 30-წუთიანი ბიჯით.")
        if start < self.now:
            raise BookingError("წარსული დროის არჩევა არ შეიძლება.")
        if start.date() > self.now.date() + timedelta(days=MAX_DAYS_AHEAD):
            raise BookingError(f"დაჯავშნა შეიძლება მაქსიმუმ {MAX_DAYS_AHEAD} დღით ადრე.")
        return end

    @staticmethod
    def _overlaps(taken, start, end):
        return any(s < end and e > start for s, e, _ in taken)

    def _slots(self, taken, opens, closes, start, end):
        slots, moment = [], opens
        while moment < closes:
            state = next((k for s, e, k in taken if s < moment + SLOT and e > moment), None)
            if state is None:
                state = "past" if moment < self.now else "free"
            slots.append({"at": moment, "state": state, "chosen": start <= moment < end})
            moment += SLOT
        return slots

    def _next_free(self, taken, start, length, closes):
        moment = start + SLOT
        while moment + length <= closes:
            if not self._overlaps(taken, moment, moment + length):
                return moment
            moment += SLOT
        return None


class RoomService:
    """ადმინისტრატორის სცენარები: ოთახების მართვა, დახურვა და დატვირთვის ანგარიში."""

    def __init__(self, conn, now):
        self.conn = conn
        self.now = floor_minute(now)
        self.rooms = RoomRepository(conn)
        self.reservations = ReservationRepository(conn)

    def save_room(self, room_id, name, building, floor, capacity, is_active, equipment_ids):
        """ქმნის ან ანახლებს ოთახს; სახელი უნიკალურია, ტევადობა 1-დან 100-მდეა."""
        name, building = name.strip(), building.strip()
        if not name or not building:
            raise BookingError("ოთახის სახელი და კორპუსი აუცილებელია.")
        if not 1 <= capacity <= 100:
            raise BookingError("ტევადობა უნდა იყოს 1-დან 100-მდე.")
        try:
            with transaction(self.conn):
                return self.rooms.save(
                    room_id, name, building, floor, capacity, is_active, equipment_ids)
        except sqlite3.IntegrityError as error:
            if "rooms.name" in str(error):
                raise BookingError("ასეთი სახელის ოთახი უკვე არსებობს.") from error
            raise

    def block_room(self, admin, room_id, start, end, reason, confirmed_ids=()):
        """ხურავს ოთახს და აუქმებს შუალედში მოხვედრილ ჯავშნებს.

        თუ არსებობს ჯავშანი, რომელიც ადმინისტრატორს ჯერ არ დაუდასტურებია, არაფერი იცვლება
        და ბრუნდება კონფლიქტების სია. წარმატებისას ბრუნდება ცარიელი სია.
        """
        reason = reason.strip()
        if not reason:
            raise BookingError("მიუთითეთ დახურვის მიზეზი.")
        if start >= end:
            raise BookingError("დასრულება დაწყებაზე გვიან უნდა იყოს.")
        if end <= self.now:
            raise BookingError("წარსული დროის დახურვა არ შეიძლება.")
        with transaction(self.conn):
            if self.rooms.get(room_id) is None:
                raise BookingError("ოთახი ვერ მოიძებნა.")
            conflicts = [r for r in self.reservations.active_in_room(room_id, start, end)
                         if r.ends_at > self.now]
            if not {r.id for r in conflicts} <= set(confirmed_ids):
                return conflicts
            for reservation in conflicts:
                self.reservations.set_status(
                    reservation.id, "cancelled", admin.id, f"ოთახი დაიხურა: {reason}", self.now)
            self.rooms.add_block(room_id, start, end, reason, admin.id)
        return []

    def reopen(self, block_id):
        """აუქმებს ოთახის დახურვას."""
        with transaction(self.conn):
            self.rooms.delete_block(block_id)

    def usage_report(self, days=7):
        """ითვლის თითოეული ოთახის დატვირთვას ბოლო `days` დღეში (დღევანდელის ჩათვლით)."""
        end = datetime.combine(self.now.date() + timedelta(days=1), datetime.min.time())
        start = end - timedelta(days=days)
        opens, closes = opening_hours(self.now.date())
        available = days * (closes - opens).total_seconds() / 60
        return [{**row, "percent": round(100 * row["minutes"] / available)}
                for row in self.reservations.usage(start, end)]
