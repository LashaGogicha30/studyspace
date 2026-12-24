# 2. დიზაინი

## Use case დიაგრამა

![Use case დიაგრამა](diagrams/use-case.svg)

## არქიტექტურული დიაგრამა

```mermaid
flowchart TB
    B["ბრაუზერი<br/>HTML + CSS"]
    subgraph APP["Flask აპლიკაცია (Python 3.13)"]
        W["web.py<br/>მარშრუტები, სესია, CSRF, შაბლონები"]
        S["services.py<br/>ბიზნეს-წესები და ტრანზაქციები"]
        R["repositories.py<br/>SQL მოთხოვნები"]
        M["models.py<br/>დომენის კლასები"]
    end
    D[("SQLite<br/>ცხრილები, ინდექსები, ტრიგერები")]
    B -->|HTTP| W
    W --> S
    W -->|მარტივი წაკითხვა| R
    S --> R
    R --> D
    S -.-> M
    R -.-> M
```

## კლასების დიაგრამა

```mermaid
classDiagram
    direction TB
    class User {
        +int id
        +str full_name
        +str email
        +str role
        +is_admin() bool
    }
    class Room {
        +int id
        +str name
        +str building
        +int capacity
        +bool is_active
        +dict equipment
    }
    class Reservation {
        +int id
        +datetime starts_at
        +datetime ends_at
        +int attendees
        +str purpose
        +str status
        +can_cancel(now) bool
        +can_check_in(now) bool
    }
    class RoomAvailability {
        +bool is_free
        +list slots
        +datetime next_free
    }
    class AuthService {
        +login(email, password) User
    }
    class ReservationService {
        +search(start, duration, attendees, equipment_ids) list
        +create(user, room_id, start, duration, attendees, purpose) int
        +cancel(user, reservation_id)
        +check_in(user, reservation_id)
        +expire_no_shows() int
    }
    class RoomService {
        +save_room(...) int
        +block_room(admin, room_id, start, end, reason, confirmed_ids) list
        +reopen(block_id)
        +usage_report(days) list
    }
    class UserRepository
    class RoomRepository
    class ReservationRepository
    User "1" --> "0..*" Reservation : ქმნის
    Room "1" --> "0..*" Reservation : აქვს
    RoomAvailability --> Room
    ReservationService ..> RoomAvailability : აბრუნებს
    AuthService --> UserRepository
    ReservationService --> ReservationRepository
    ReservationService --> RoomRepository
    RoomService --> ReservationRepository
    RoomService --> RoomRepository
    UserRepository ..> User
    RoomRepository ..> Room
    ReservationRepository ..> Reservation
```

## Sequence დიაგრამა 1: დაჯავშნა (UC-1)

```mermaid
sequenceDiagram
    actor S as სტუდენტი
    participant W as web.py
    participant V as ReservationService
    participant R as Repositories
    participant D as SQLite
    S->>W: POST /rooms/1/book
    W->>W: CSRF და როლის შემოწმება
    W->>V: create(user, room, start, ...)
    V->>V: დროის წესების შემოწმება
    V->>D: BEGIN IMMEDIATE
    V->>R: ოთახი და აქტიური ჯავშნები
    R-->>V: Room, [Reservation]
    V->>R: add(...)
    R->>D: INSERT INTO reservations
    D->>D: ტრიგერი ამოწმებს გადაფარვას
    alt დრო თავისუფალია
        D-->>V: ok
        V->>D: COMMIT
        W-->>S: 302, „ჩემი ჯავშნები“
    else დრო დაკავებულია
        D-->>V: IntegrityError (room_overlap)
        V->>D: ROLLBACK
        V-->>W: BookingError
        W-->>S: 409, შეტყობინება და შევსებული ფორმა
    end
```

## Sequence დიაგრამა 2: ოთახის დახურვა (UC-3)

```mermaid
sequenceDiagram
    actor A as ადმინისტრატორი
    participant W as web.py
    participant V as RoomService
    participant D as SQLite
    A->>W: POST /admin/rooms/3/block
    W->>V: block_room(..., confirmed_ids=[])
    V->>D: BEGIN IMMEDIATE, კონფლიქტების ძებნა
    D-->>V: ჯავშნები 12 და 15
    V-->>W: [12, 15], ცვლილების გარეშე
    W-->>A: 409, გასაუქმებელი ჯავშნების სია
    A->>W: დადასტურება (confirmed = 12, 15)
    W->>V: block_room(..., confirmed_ids=[12, 15])
    V->>D: BEGIN IMMEDIATE, კონფლიქტების ძებნა
    alt სია არ შეცვლილა
        V->>D: ჯავშნების გაუქმება, INSERT room_blocks, COMMIT
        W-->>A: „ოთახი დაიხურა“
    else გაჩნდა ახალი ჯავშანი
        V-->>W: განახლებული სია
        W-->>A: 409, თავიდან დადასტურება
    end
```

## მონაცემთა ბაზის სქემა

7 ცხრილი; სრული სკრიპტი: [`studyspace/schema.sql`](../studyspace/schema.sql).

```mermaid
erDiagram
    users ||--o{ reservations : "ქმნის"
    rooms ||--o{ reservations : "იჯავშნება"
    rooms ||--o{ room_blocks : "იხურება"
    users ||--o{ room_blocks : "ხურავს"
    rooms ||--o{ room_equipment : ""
    equipment ||--o{ room_equipment : ""
    reservations ||--o{ reservation_events : "ისტორია"
    users {
        int id PK
        text full_name
        text email UK
        text password_hash
        text role
    }
    rooms {
        int id PK
        text name UK
        text building
        int floor
        int capacity
        int is_active
    }
    equipment {
        int id PK
        text name UK
    }
    room_equipment {
        int room_id PK, FK
        int equipment_id PK, FK
    }
    reservations {
        int id PK
        int room_id FK
        int user_id FK
        text starts_at
        text ends_at
        int attendees
        text purpose
        text status
        text created_at
    }
    room_blocks {
        int id PK
        int room_id FK
        text starts_at
        text ends_at
        text reason
        int created_by FK
    }
    reservation_events {
        int id PK
        int reservation_id FK
        text status
        int actor_id FK
        text note
        text created_at
    }
```

## არქიტექტურული გადაწყვეტილებები

- [ADR-001: მონაცემთა ბაზად SQLite](adr/001-sqlite.md)
- [ADR-002: ორმაგი ჯავშნის აკრძალვა ბაზის დონეზე](adr/002-double-booking.md)
