"""საერთო ფიქსტურები: ცარიელი ბაზა ფაილში, მართვადი საათი და HTTP კლიენტი."""

import re
import shutil
from datetime import datetime

import pytest

from studyspace import create_app
from studyspace.db import connect, create_schema
from studyspace.repositories import UserRepository
from studyspace.seed import insert_reference_data
from studyspace.services import ReservationService, RoomService

MONDAY_9 = datetime(2026, 3, 2, 9, 0)


class Clock:
    """საათი, რომელსაც ტესტი თავად ატრიალებს."""

    def __init__(self, now):
        self.now = now

    def __call__(self):
        return self.now


@pytest.fixture
def clock():
    return Clock(MONDAY_9)


@pytest.fixture(scope="session")
def template_db(tmp_path_factory):
    """ერთხელ შექმნილი ბაზა: პაროლების ჰეშირება განზრახ ნელია, ამიტომ ტესტები ასლს იყენებს."""
    path = tmp_path_factory.mktemp("db") / "template.db"
    conn = connect(path)
    create_schema(conn)
    insert_reference_data(conn)
    conn.close()
    return path


@pytest.fixture
def db_path(template_db, tmp_path):
    return shutil.copy(template_db, tmp_path / "test.db")


@pytest.fixture
def conn(db_path):
    connection = connect(db_path)
    yield connection
    connection.close()


@pytest.fixture
def users(conn):
    """nino, giorgi: სტუდენტები; admin: ადმინისტრატორი."""
    repo = UserRepository(conn)
    return {"nino": repo.get(1), "giorgi": repo.get(2), "admin": repo.get(5)}


@pytest.fixture
def booking(conn, clock):
    """აბრუნებს სერვისს საათის მიმდინარე დროით."""
    return lambda: ReservationService(conn, clock())


@pytest.fixture
def rooms(conn, clock):
    return lambda: RoomService(conn, clock())


class Browser:
    """სატესტო კლიენტი, რომელიც CSRF ტოკენს გვერდიდან კითხულობს."""

    def __init__(self, client):
        self.client = client

    def get(self, url):
        return self.client.get(url)

    def post(self, url, page=None, **data):
        html = self.client.get(page or url).get_data(as_text=True)
        token = re.search(r'name="csrf" value="([^"]+)"', html).group(1)
        return self.client.post(url, data={"csrf": token, **data}, follow_redirects=True)

    def login(self, name, password="student-demo"):
        return self.post("/login", email=f"{name}@studyspace.test", password=password)


@pytest.fixture
def browser(db_path, clock):
    app = create_app({"TESTING": True, "DATABASE": str(db_path), "NOW": clock, "SECRET_KEY": "test"})
    return Browser(app.test_client())
