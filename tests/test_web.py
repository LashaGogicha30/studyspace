"""სცენარები HTTP-ით თავიდან ბოლომდე და უსაფრთხოება."""

import re
from datetime import datetime


def test_student_scenario_book_and_check_in(browser, clock):
    browser.login("nino")
    page = browser.get("/rooms?day=2026-03-02&time=10:00&duration=60&attendees=3").get_data(as_text=True)
    assert "A-101" in page and "B-015" not in page  # B-015 ორადგილიანია

    url = "/rooms/1/book?start=2026-03-02T10:00&duration=60&attendees=3"
    done = browser.post(
        "/rooms/1/book", page=url, start="2026-03-02T10:00", duration=60, attendees=3, purpose="სემინარი")
    assert "ოთახი A-101 დაჯავშნილია" in done.get_data(as_text=True)

    clock.now = datetime(2026, 3, 2, 10, 5)
    done = browser.post("/reservations/1/check_in", page="/reservations")
    assert "მისვლა დადასტურდა" in done.get_data(as_text=True)


def test_admin_scenario_block_with_confirmation(browser):
    browser.login("nino")
    browser.post("/rooms/1/book", page="/rooms/1/book?start=2026-03-02T10:00",
                 start="2026-03-02T10:00", duration=60, attendees=2, purpose="სემინარი")
    browser.post("/logout", page="/rooms")
    browser.login("admin", "admin-demo")
    form = {"start": "2026-03-02T09:00", "end": "2026-03-02T12:00", "reason": "რემონტი"}
    first = browser.post("/admin/rooms/1/block", **form)
    assert first.status_code == 409 and "ნინო ბერიძე" in first.get_data(as_text=True)
    second = browser.post("/admin/rooms/1/block", confirmed=1, **form)
    assert "ოთახი A-101 დაიხურა" in second.get_data(as_text=True)


def test_wrong_password_and_roles(browser):
    assert browser.login("nino", "wrong").status_code == 401
    assert browser.get("/rooms").status_code == 302
    browser.login("nino")
    assert browser.get("/admin/rooms").status_code == 403


def test_post_without_csrf_token_is_rejected(browser):
    browser.login("nino")
    assert browser.client.post("/logout").status_code == 400


def test_malformed_input_does_not_crash(browser):
    browser.login("nino")
    for url in ("/rooms?day=abc&time=1", "/rooms?day=2026-03-02&time=10:00&duration=x&attendees=-5",
                "/rooms/1/book?start=bad", "/rooms?day=9999-12-31&time=21:30&duration=60"):
        assert browser.client.get(url, follow_redirects=True).status_code == 200


def test_all_pages_render(browser):
    browser.login("admin", "admin-demo")
    for url in ("/admin/rooms", "/admin/rooms/new", "/admin/rooms/1", "/admin/report?days=30"):
        assert browser.get(url).status_code == 200


def test_occupied_slot_shows_message_and_keeps_form(browser):
    form = {"start": "2026-03-02T10:00", "duration": 60, "attendees": 2, "purpose": "სემინარი"}
    page = "/rooms/1/book?start=2026-03-02T10:00"
    browser.login("nino")
    browser.post("/rooms/1/book", page=page, **form)
    browser.post("/logout", page="/rooms")
    browser.login("giorgi")
    answer = browser.post("/rooms/1/book", page=page, **form)
    assert answer.status_code == 409
    assert "უკვე დაკავებულია" in answer.get_data(as_text=True)
    assert 'value="სემინარი"' in answer.get_data(as_text=True)


def test_admin_adds_room_and_reopens_blocked_one(browser):
    browser.login("admin", "admin-demo")
    saved = browser.post("/admin/rooms/new", name="D-1", building="ახალი", floor=1, capacity=5,
                         is_active="on", equipment=1)
    assert "D-1" in saved.get_data(as_text=True)
    assert browser.post("/admin/rooms/new", name="D-1", building="ახალი", floor=1,
                        capacity=5).status_code == 409
    browser.post("/admin/rooms/1/block", start="2026-03-02T09:00", end="2026-03-02T12:00",
                 reason="რემონტი")
    done = browser.post("/admin/blocks/1/delete", page="/admin/rooms")
    assert "დახურული ოთახი არ არის" in done.get_data(as_text=True)


def test_only_free_hides_occupied_rooms_and_says_how_many(browser):
    browser.login("nino")
    browser.post("/rooms/1/book", page="/rooms/1/book?start=2026-03-02T10:00",
                 start="2026-03-02T10:00", duration=60, attendees=2, purpose="სემინარი")
    url = "/rooms?day=2026-03-02&time=10:00&duration=60&only_free=1"
    page = browser.get(url).get_data(as_text=True)
    assert "A-101" not in page and "A-204" in page
    assert "დამალულია 1 დაკავებული ოთახი" in page


def test_only_free_explains_when_everything_is_occupied(browser):
    browser.login("nino")
    browser.post("/rooms/7/book", page="/rooms/7/book?start=2026-03-02T10:00",
                 start="2026-03-02T10:00", duration=60, attendees=15, purpose="სემინარი")
    page = browser.get("/rooms?day=2026-03-02&time=10:00&duration=60&attendees=15"
                       "&equipment=4&only_free=1").get_data(as_text=True)
    assert "ყველა შესაფერისი ოთახი დაკავებულია (1)" in page
    link = re.search(r'href="([^"]+)">ყველას ჩვენება', page).group(1)
    assert "attendees=15" in link and "equipment=4" in link and "only_free" not in link


def test_only_free_choice_stays_checked(browser):
    browser.login("nino")
    url = "/rooms?day=2026-03-02&time=10:00&duration=60&attendees=1"
    checked = 'name="only_free" value="1" checked'
    assert checked in browser.get(url + "&only_free=1").get_data(as_text=True)
    assert checked not in browser.get(url).get_data(as_text=True)


def test_report_csv_opens_in_excel(browser):
    browser.login("admin", "admin-demo")
    browser.post("/admin/rooms/new", name="=1+1", building="ახალი", floor=1, capacity=5)
    answer = browser.get("/admin/report.csv?days=7")
    assert answer.data.startswith(b"\xef\xbb\xbf") and answer.mimetype == "text/csv"
    text = answer.data.decode("utf-8-sig")
    lines = text.splitlines()
    assert lines[0] == "პერიოდი,2026-02-24 – 2026-03-02"
    assert lines[1].startswith("ოთახი,") and "'=1+1," in text


def test_report_csv_totals(browser, booking, users):
    for room_id, name in ((1, "nino"), (2, "giorgi")):
        booking().create(users[name], room_id, datetime(2026, 3, 2, 10, 0), 90, 1, "სემინარი")
    browser.login("admin", "admin-demo")
    last = browser.get("/admin/report.csv?days=7").data.decode("utf-8-sig").splitlines()[-1]
    # 180 წუთი 7 ოთახის 7 დღეზე 0.4%-ია; დამრგვალებული პროცენტების საშუალო 1-ს მოგვცემდა
    assert last.split(",")[1:] == ["0", "3.0", "2", "0", "0"]


def test_report_csv_is_admin_only(browser):
    browser.login("nino")
    assert browser.get("/admin/report.csv").status_code == 403
