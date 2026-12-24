# StudySpace

უნივერსიტეტის სასწავლო ოთახების დაჯავშნის სისტემა. სტუდენტი პოულობს თავისუფალ ოთახს, ჯავშნის და მისვლას ადასტურებს; ადმინისტრატორი ოთახებს მართავს და დატვირთვას ხედავს.

ფინალური პროექტი, CS621: პრაქტიკული AI IT პროექტებისთვის.

![ოთახის ძებნა](docs/images/search.png)

## გაშვება

საჭიროა Python 3.13. ბრძანებები გაუშვით პროექტის საქაღალდიდან.

```powershell
python -m pip install -r requirements-dev.txt
python -m flask --app studyspace init-db
python -m flask --app studyspace run
```

გახსენით <http://localhost:5000>.

`init-db` ბაზას თავიდან ქმნის და საცდელ მონაცემებს ავსებს; არსებული მონაცემები იშლება.

### Docker

```powershell
docker compose up --build
```

გახსენით <http://localhost:8000>. ბაზა პირველ გაშვებაზე თავისით იქმნება.

## სადემონსტრაციო ანგარიშები

| როლი | ელფოსტა | პაროლი |
|---|---|---|
| სტუდენტი | `nino@studyspace.test` | `student-demo` |
| სტუდენტი | `giorgi@studyspace.test` | `student-demo` |
| ადმინისტრატორი | `admin@studyspace.test` | `admin-demo` |

## ტესტები

```powershell
python -m pytest --cov=studyspace
```

## ტექნოლოგიები

Python 3.13, Flask, SQLite, Jinja, pytest, Docker, GitHub Actions. AI ინსტრუმენტი: Claude Code.

## დოკუმენტაცია

| კომპონენტი | ფაილი |
|---|---|
| 1. მოთხოვნები | [docs/01-requirements.md](docs/01-requirements.md) |
| 2. დიზაინი და ADR | [docs/02-design.md](docs/02-design.md), [docs/adr](docs/adr) |
| 3. იმპლემენტაცია | [studyspace](studyspace), [schema.sql](studyspace/schema.sql), [seed.py](studyspace/seed.py) |
| 4. ტესტირება | [docs/03-testing.md](docs/03-testing.md), [tests](tests) |
| 5. არქიტექტურა და სახელმძღვანელო | [docs/04-architecture.md](docs/04-architecture.md), [docs/05-user-guide.md](docs/05-user-guide.md) |
| 6. AI ჟურნალი | [docs/06-ai-journal.md](docs/06-ai-journal.md) |
| გუნდი და წვლილი | [docs/07-team.md](docs/07-team.md) |
