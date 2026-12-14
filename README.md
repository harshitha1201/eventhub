# EventHub: Campus Event Management (CS 4400 Phase IV)

EventHub is a full-stack app for browsing, creating, registering for and reviewing campus events.
It keeps structured data in **SQLite** (SQL) and reviews plus activity logs in **MongoDB** (NoSQL).

| Layer | Technology |
|---|---|
| Frontend | Jinja2 HTML templates, CSS, Chart.js (CDN) |
| Backend | Python 3.10+, Flask |
| SQL DB | SQLite 3 (file `eventhub.db`) |
| NoSQL DB | MongoDB 6/7 (database `eventhub`) |

## 1. Requirements
- Python 3.10+
- MongoDB running on `localhost:27017`. Either:
  - **Docker:** `docker compose up -d` (uses the included `docker-compose.yml`), or
  - **Local install:** MongoDB Community Server (`brew services start mongodb-community` on macOS, or the Windows service)
- SQLite needs no install; it ships with Python.

## 2. Setup and run
```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python seed/seed_sql.py          # creates eventhub.db from sql/schema.sql + generated data
python seed/seed_mongo.py        # loads reviews/activity_logs and CREATES THE INDEXES
python app.py                    # open http://127.0.0.1:5000
```
Optional environment variables: `MONGO_URI` (default `mongodb://localhost:27017`), `MONGO_DB` (default `eventhub`), `SQLITE_PATH`.
To reset all data, run both seed scripts again. Event dates are generated relative to today, so there are always past and upcoming events.

## 3. Where everything is
| Component | Location |
|---|---|
| Backend / app logic | `app.py`, `db.py` |
| Frontend | `templates/*.html`, `static/style.css` |
| SQL schema (tables, PK/FK, UNIQUE, CHECK, indexes) | `sql/schema.sql` |
| SQL seed data | `seed/seed_sql.py` |
| NoSQL seed data + **index creation** | `seed/seed_mongo.py` (`create_indexes()`) |
| Index diagnostics (explain) | `/index-demo` page, `explain_find()` in `app.py` |

## 4. Data model
**SQL (6 entities):** `users`, `organizers`, `venues`, `categories`, `events` (FK to organizer, venue and category), `registrations` (FK to user and event, `UNIQUE(user_id, event_id)`, cascade on delete).

**NoSQL (2 collections):**
- `reviews`: `{event_id, user_id, user_name, rating, comment, tags[], created_at, photos?[], would_recommend?}`. Optional fields vary from document to document.
- `activity_logs`: `{user_id, action, event_id?, metadata?{...}, ts}`. An append-only, high-volume log whose metadata depends on the action.

**MongoDB indexes**
| Index | Key | Access pattern | Used by |
|---|---|---|---|
| `event_recent_reviews` | `{event_id: 1, created_at: -1}` | 20 newest reviews for an event, plus rating aggregates by event | Event page, Browse ratings |
| `user_timeline` | `{user_id: 1, ts: -1}` | A user's latest activity, newest first | My Page activity |
| `tags_multikey` | `{tags: 1}` | Reviews containing a given tag | Event page tag filter |

The compound index handles both the equality match and the sort, so MongoDB reads only the matching index entries in order: there is no collection scan and no in-memory SORT. The `/index-demo` page shows `totalDocsExamined` and `totalKeysExamined` for the same query run with the index and with `hint({$natural:1})` (a full collection scan).

## 5. Requirement → feature map
| Requirement | Feature |
|---|---|
| Operation using 3+ SQL tables (×2) | Browse (events ⋈ venues ⋈ categories ⋈ organizers ⟕ registrations); My Page registrations (registrations ⋈ events ⋈ venues ⋈ categories ⋈ organizers) |
| Aggregation / ranking (×2) | Dashboard: registrations and revenue by category, fill-rate ranking, organizer `RANK()` leaderboard, weekly timeline |
| Create / update / delete (×2) | Register (C) / cancel (D); create event (C), edit event (U), delete event (D, cascades) |
| User-controlled query (×2) | Browse search, category, organizer, date range and sort; Dashboard date range and organizer filter |
| NoSQL read/write feature | Post review (write); reviews and rating distribution on Event page (read); activity log written on every action |
| NoSQL access patterns (2+) | Recent reviews by event; user activity timeline; tag filter; top-rated aggregation |
| Dynamic outputs | Dashboard charts and tables (SQL, 3+ tables, react to filters); Top-rated and tag charts (MongoDB) |

## 6. Demo script
1. **Connected SQL:** on Browse, search "AI", filter by category, and sort by fill rate.
2. **NoSQL + index:** open a past event to see its reviews (indexed query), then open **Index Demo** and compare docs examined.
3. **Dynamic interaction:** change the Dashboard date range or organizer and watch the charts update.
4. **Database update:** register for an upcoming event. The seat count on Browse, the Dashboard totals, My Page and the activity log all update. Edit an event's capacity, or post a review on a past event you attended and watch the rating and tag charts change.
