"""HTTP ფენა: მარშრუტები, სესია, CSRF დაცვა და შაბლონები."""

import csv
import io
import secrets
from datetime import datetime, timedelta
from functools import wraps

from flask import (
    Blueprint, abort, current_app, flash, g, redirect, render_template, request, session, url_for,
)

from .db import connect
from .models import DURATIONS, MAX_DAYS_AHEAD, BookingError
from .repositories import RoomRepository, UserRepository
from .services import AuthService, ReservationService, RoomService, floor_minute, next_slot, opening_hours

bp = Blueprint("web", __name__)

WEEKDAYS = ("ორშ", "სამ", "ოთხ", "ხუთ", "პარ", "შაბ", "კვი")
MONTHS = ("იან", "თებ", "მარ", "აპრ", "მაი", "ივნ", "ივლ", "აგვ", "სექ", "ოქტ", "ნოე", "დეკ")


def register(app):
    """აერთებს მარშრუტებს, ფილტრებსა და შეცდომის გვერდებს აპლიკაციასთან."""
    app.register_blueprint(bp)
    app.teardown_appcontext(_close_db)
    app.add_template_filter(format_day, "day")
    app.add_template_filter(lambda m: m.strftime("%H:%M"), "clock")
    app.add_template_filter(format_duration, "duration")
    app.context_processor(lambda: {"user": g.get("user"), "csrf_token": csrf_token})
    for code, text in {
        400: "მოთხოვნა არასწორია ან ფორმას ვადა გაუვიდა. დაბრუნდით და თავიდან სცადეთ.",
        403: "ამ გვერდზე წვდომა მხოლოდ ადმინისტრატორს აქვს.",
        404: "ასეთი გვერდი არ არსებობს.",
    }.items():
        app.register_error_handler(
            code, lambda error, text=text: (render_template("error.html", text=text), error.code))


def format_day(moment):
    """აფორმატებს თარიღს ქართულად, მაგ. „ხუთ, 24 დეკ“."""
    return f"{WEEKDAYS[moment.weekday()]}, {moment.day} {MONTHS[moment.month - 1]}"


def format_duration(minutes):
    """აფორმატებს ხანგრძლივობას, მაგ. 90 → „1 სთ 30 წთ“."""
    hours, rest = divmod(minutes, 60)
    return " ".join(p for p in (f"{hours} სთ" if hours else "", f"{rest} წთ" if rest else "") if p)


def get_db():
    """აბრუნებს მიმდინარე მოთხოვნის კავშირს ბაზასთან."""
    if "db" not in g:
        g.db = connect(current_app.config["DATABASE"])
    return g.db


def _close_db(_error):
    if conn := g.pop("db", None):
        conn.close()


def now():
    """აბრუნებს აპლიკაციის საათის მიმდინარე დროს წუთის სიზუსტით."""
    return floor_minute(current_app.config["NOW"]())


def csrf_token():
    """აბრუნებს სესიის CSRF ტოკენს და საჭიროებისას ქმნის მას."""
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(24)
    return session["csrf"]


@bp.before_request
def prepare_request():
    """ამოწმებს CSRF ტოკენს, ტვირთავს მომხმარებელს და ათავისუფლებს ვადაგასულ ჯავშნებს."""
    if request.method == "POST":
        expected = session.get("csrf", "")
        if not expected or not secrets.compare_digest(expected, request.form.get("csrf", "")):
            abort(400)
    g.user = UserRepository(get_db()).get(session["user_id"]) if "user_id" in session else None
    if g.user:
        ReservationService(get_db(), now()).expire_no_shows()


def role_required(role):
    """დეკორატორი: უშვებს მხოლოდ მითითებული როლის მქონე მომხმარებელს."""
    def decorate(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if g.user is None:
                return redirect(url_for("web.login"))
            if g.user.role != role:
                abort(403)
            return view(*args, **kwargs)
        return wrapped
    return decorate


def _int(name, default=0):
    return request.values.get(name, default, type=int)


def _datetime(name):
    try:
        return datetime.strptime(request.values.get(name, ""), "%Y-%m-%dT%H:%M")
    except ValueError:
        raise BookingError("თარიღი ან დრო არასწორია.") from None


# ---------- შესვლა ----------

@bp.get("/")
def home():
    """გადაამისამართებს მომხმარებელს მისი როლის მთავარ გვერდზე."""
    if g.user is None:
        return redirect(url_for("web.login"))
    return redirect(url_for("web.admin_rooms" if g.user.is_admin else "web.search"))


@bp.route("/login", methods=["GET", "POST"])
def login():
    """შესვლის გვერდი."""
    if request.method == "POST":
        try:
            user = AuthService(get_db()).login(
                request.form.get("email", ""), request.form.get("password", ""))
        except BookingError as error:
            flash(str(error), "error")
            return render_template("login.html", email=request.form.get("email", "")), 401
        session.clear()
        session["user_id"] = user.id
        return redirect(url_for("web.home"))
    return render_template("login.html", email="")


@bp.post("/logout")
def logout():
    """ასრულებს სესიას."""
    session.clear()
    return redirect(url_for("web.login"))


# ---------- სტუდენტი ----------

@bp.get("/rooms")
@role_required("student")
def search():
    """UC-1, ნაბიჯი 1: თავისუფალი ოთახების ძებნა."""
    current = now()
    start, results = next_slot(current), []
    duration = _int("duration", 60)
    attendees = max(1, _int("attendees", 1))
    equipment_ids = request.args.getlist("equipment", type=int)
    only_free = "only_free" in request.args
    try:
        if "day" in request.args:
            start = _parse_start()
        results = ReservationService(get_db(), current).search(
            start, duration, attendees, equipment_ids)
    except BookingError as error:
        flash(str(error), "error")
    free = [item for item in results if item.is_free]
    hidden = len(results) - len(free) if only_free else 0
    opens, closes = opening_hours(current.date())
    times = [opens + timedelta(minutes=30 * i) for i in range(int((closes - opens).seconds / 1800))]
    return render_template(
        "search.html", results=free if only_free else results, free_count=len(free), hidden=hidden, start=start, duration=duration, attendees=attendees,
        chosen_equipment=equipment_ids, only_free=only_free, equipment=RoomRepository(get_db()).list_equipment(),
        durations=DURATIONS, times=times, min_day=current.date(),
        max_day=current.date() + timedelta(days=MAX_DAYS_AHEAD))


def _parse_start():
    try:
        return datetime.strptime(
            f"{request.args.get('day')} {request.args.get('time')}", "%Y-%m-%d %H:%M")
    except ValueError:
        raise BookingError("თარიღი ან დრო არასწორია.") from None


@bp.route("/rooms/<int:room_id>/book", methods=["GET", "POST"])
@role_required("student")
def book(room_id):
    """UC-1, ნაბიჯი 2: ჯავშნის დეტალები და შენახვა."""
    room = RoomRepository(get_db()).get(room_id)
    if room is None or not room.is_active:
        abort(404)
    try:
        start = _datetime("start")
    except BookingError as error:
        flash(str(error), "error")
        return redirect(url_for("web.search"))
    duration, attendees = _int("duration", 60), _int("attendees", 1)
    purpose = request.form.get("purpose", "")
    code = 200
    if request.method == "POST":
        try:
            ReservationService(get_db(), now()).create(
                g.user, room_id, start, duration, attendees, purpose)
            flash(f"ოთახი {room.name} დაჯავშნილია. მისვლისას დაადასტურეთ ჯავშანი.", "success")
            return redirect(url_for("web.my_reservations"))
        except BookingError as error:
            flash(str(error), "error")
            code = 409
    return render_template(
        "book.html", room=room, start=start, end=start + timedelta(minutes=duration),
        duration=duration, attendees=attendees, purpose=purpose), code


@bp.get("/reservations")
@role_required("student")
def my_reservations():
    """UC-2: საკუთარი ჯავშნების სია."""
    upcoming, history = ReservationService(get_db(), now()).list_for(g.user)
    return render_template("reservations.html", upcoming=upcoming, history=history, now=now())


@bp.post("/reservations/<int:reservation_id>/<any(check_in, cancel):action>")
@role_required("student")
def change_reservation(reservation_id, action):
    """UC-2: მისვლის დადასტურება ან გაუქმება."""
    try:
        getattr(ReservationService(get_db(), now()), action)(g.user, reservation_id)
        flash("მისვლა დადასტურდა." if action == "check_in" else "ჯავშანი გაუქმდა.", "success")
    except BookingError as error:
        flash(str(error), "error")
    return redirect(url_for("web.my_reservations"))


# ---------- ადმინისტრატორი ----------

@bp.get("/admin/rooms")
@role_required("admin")
def admin_rooms():
    """ოთახებისა და დახურვების სია."""
    rooms = RoomRepository(get_db())
    return render_template("admin_rooms.html", rooms=rooms.list(), blocks=rooms.upcoming_blocks(now()))


@bp.route("/admin/rooms/new", methods=["GET", "POST"])
@bp.route("/admin/rooms/<int:room_id>", methods=["GET", "POST"])
@role_required("admin")
def admin_room(room_id=None):
    """ოთახის დამატება ან რედაქტირება."""
    rooms = RoomRepository(get_db())
    room = rooms.get(room_id) if room_id else None
    if room_id and room is None:
        abort(404)
    form = {
        "name": room.name if room else "", "building": room.building if room else "",
        "floor": room.floor if room else 1, "capacity": room.capacity if room else 4,
        "is_active": room.is_active if room else True,
        "equipment": list(room.equipment) if room else [],
    }
    code = 200
    if request.method == "POST":
        form = {
            "name": request.form.get("name", ""), "building": request.form.get("building", ""),
            "floor": _int("floor", 1), "capacity": _int("capacity"),
            "is_active": "is_active" in request.form,
            "equipment": request.form.getlist("equipment", type=int),
        }
        try:
            RoomService(get_db(), now()).save_room(
                room_id, form["name"], form["building"], form["floor"], form["capacity"],
                form["is_active"], form["equipment"])
            flash("ოთახი შენახულია.", "success")
            return redirect(url_for("web.admin_rooms"))
        except BookingError as error:
            flash(str(error), "error")
            code = 409
    return render_template(
        "admin_room.html", room=room, form=form, equipment=rooms.list_equipment()), code


@bp.route("/admin/rooms/<int:room_id>/block", methods=["GET", "POST"])
@role_required("admin")
def admin_block(room_id):
    """UC-3: ოთახის დროებითი დახურვა, კონფლიქტების გადახედვით."""
    room = RoomRepository(get_db()).get(room_id)
    if room is None:
        abort(404)
    current = now()
    start = next_slot(current)
    form = {"start": f"{start:%Y-%m-%dT%H:%M}", "end": f"{start + timedelta(hours=2):%Y-%m-%dT%H:%M}",
            "reason": ""}
    conflicts, code = [], 200
    if request.method == "POST":
        form = {key: request.form.get(key, "") for key in form}
        try:
            conflicts = RoomService(get_db(), current).block_room(
                g.user, room_id, _datetime("start"), _datetime("end"), form["reason"],
                request.form.getlist("confirmed", type=int))
            if not conflicts:
                flash(f"ოთახი {room.name} დაიხურა.", "success")
                return redirect(url_for("web.admin_rooms"))
        except BookingError as error:
            flash(str(error), "error")
        code = 409
    return render_template("admin_block.html", room=room, form=form, conflicts=conflicts), code


@bp.post("/admin/blocks/<int:block_id>/delete")
@role_required("admin")
def admin_reopen(block_id):
    """ოთახის ხელახლა გახსნა."""
    RoomService(get_db(), now()).reopen(block_id)
    flash("ოთახი ისევ ხელმისაწვდომია.", "success")
    return redirect(url_for("web.admin_rooms"))


@bp.get("/admin/report")
@role_required("admin")
def admin_report():
    """ოთახების დატვირთვის ანგარიში 7 ან 30 დღეზე."""
    days = _report_days()
    return render_template(
        "admin_report.html", rows=RoomService(get_db(), now()).usage_report(days), days=days)


@bp.get("/admin/report.csv")
@role_required("admin")
def admin_report_csv():
    """დატვირთვის ანგარიში CSV ფაილად, Excel-ისთვის."""
    days = _report_days()
    rows = RoomService(get_db(), now()).usage_report(days)
    last = now().date()
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["პერიოდი", f"{last - timedelta(days=days - 1)} – {last}"])
    writer.writerow(["ოთახი", "დატვირთვა (%)", "საათი", "ჯავშანი", "გაუქმდა", "არ მოვიდა"])
    for row in rows:
        writer.writerow([_csv_text(row["name"]), row["percent"], f"{row['minutes'] / 60:.1f}",
                         row["total"], row["cancelled"], row["no_shows"]])
    total = {key: sum(row[key] for row in rows)
             for key in ("minutes", "available", "total", "cancelled", "no_shows")}
    writer.writerow(["სულ (დატვირთვა: საშუალო)", round(100 * total["minutes"] / max(total["available"], 1)),
                     f"{total['minutes'] / 60:.1f}", total["total"], total["cancelled"],
                     total["no_shows"]])
    # utf-8-sig: BOM-ის გარეშე Excel ქართულ ტექსტს არასწორად ხსნის
    return current_app.response_class(
        buffer.getvalue().encode("utf-8-sig"), mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename=studyspace-{last}-{days}d.csv"})


def _report_days():
    return 30 if _int("days", 7) == 30 else 7


def _csv_text(text):
    # აპოსტროფი Excel-ს უშლის, რომ ტექსტი ფორმულად შეასრულოს
    return f"'{text}" if text.startswith(("=", "+", "-", "@", "\t", "\r")) else text
