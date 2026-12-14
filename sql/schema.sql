PRAGMA foreign_keys = ON;

DROP TABLE IF EXISTS registrations;
DROP TABLE IF EXISTS events;
DROP TABLE IF EXISTS categories;
DROP TABLE IF EXISTS venues;
DROP TABLE IF EXISTS organizers;
DROP TABLE IF EXISTS users;

CREATE TABLE users (
    user_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT    NOT NULL,
    email       TEXT    NOT NULL UNIQUE,
    major       TEXT,
    created_at  TEXT    NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE organizers (
    org_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT NOT NULL UNIQUE,
    contact_email TEXT NOT NULL
);

CREATE TABLE venues (
    venue_id  INTEGER PRIMARY KEY AUTOINCREMENT,
    name      TEXT    NOT NULL UNIQUE,
    building  TEXT    NOT NULL,
    capacity  INTEGER NOT NULL CHECK (capacity > 0)
);

CREATE TABLE categories (
    category_id INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL UNIQUE
);

CREATE TABLE events (
    event_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    title        TEXT    NOT NULL,
    description  TEXT,
    org_id       INTEGER NOT NULL REFERENCES organizers(org_id) ON DELETE RESTRICT,
    venue_id     INTEGER NOT NULL REFERENCES venues(venue_id)   ON DELETE RESTRICT,
    category_id  INTEGER NOT NULL REFERENCES categories(category_id) ON DELETE RESTRICT,
    start_time   TEXT    NOT NULL,              -- 'YYYY-MM-DD HH:MM'
    capacity     INTEGER NOT NULL CHECK (capacity > 0),
    price        REAL    NOT NULL DEFAULT 0 CHECK (price >= 0)
);

CREATE TABLE registrations (
    reg_id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id        INTEGER NOT NULL REFERENCES users(user_id)   ON DELETE CASCADE,
    event_id       INTEGER NOT NULL REFERENCES events(event_id) ON DELETE CASCADE,
    registered_at  TEXT    NOT NULL DEFAULT (datetime('now')),
    ticket_price   REAL    NOT NULL CHECK (ticket_price >= 0),
    UNIQUE (user_id, event_id)                  -- a user registers once per event
);

-- Supporting indexes for the most common SQL access paths
CREATE INDEX idx_events_start      ON events(start_time);
CREATE INDEX idx_events_category   ON events(category_id);
CREATE INDEX idx_reg_event         ON registrations(event_id);
CREATE INDEX idx_reg_registered_at ON registrations(registered_at);
