"""StudySpace: უნივერსიტეტის სასწავლო ოთახების დაჯავშნის სისტემა."""

import os
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path

import click
from flask import Flask

TBILISI = timezone(timedelta(hours=4))


def tbilisi_now():
    """აბრუნებს თბილისის მიმდინარე დროს (საქართველოში საათი არ გადადის)."""
    return datetime.now(TBILISI).replace(tzinfo=None)


def create_app(config=None):
    """ქმნის Flask აპლიკაციას. ტესტები config-ით ცვლის ბაზასა და საათს (NOW)."""
    app = Flask(__name__)
    instance = Path(os.environ.get("STUDYSPACE_DATA", Path(app.root_path).parent / "instance"))
    app.config.update(
        DATABASE=str(instance / "studyspace.db"),
        NOW=tbilisi_now,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        MAX_CONTENT_LENGTH=64 * 1024,
    )
    app.config.update(config or {})
    if not app.config.get("SECRET_KEY"):
        app.config["SECRET_KEY"] = _load_secret_key(instance)

    from . import web
    web.register(app)

    @app.cli.command("init-db")
    @click.option("--if-missing", is_flag=True, help="არსებულ ბაზას ხელს არ ახლებს.")
    def init_db(if_missing):
        """ქმნის ბაზას თავიდან და ავსებს საცდელი მონაცემებით."""
        from .seed import rebuild
        path = Path(app.config["DATABASE"])
        if if_missing and path.exists():
            click.echo("Database already exists.")
            return
        rebuild(path, app.config["NOW"]())
        # ASCII ტექსტი: Windows-ის cp1252 კონსოლი ქართულ სიმბოლოებზე ვარდება
        click.echo("Database created with demo data.")

    return app


def _load_secret_key(instance):
    """კითხულობს გასაღებს გარემოდან ან ფაილიდან; პირველ გაშვებაზე თავად ქმნის."""
    if key := os.environ.get("SECRET_KEY"):
        return key
    path = instance / "secret_key"
    if not path.exists():
        instance.mkdir(parents=True, exist_ok=True)
        path.write_text(secrets.token_hex(32), encoding="ascii")
    return path.read_text(encoding="ascii")
