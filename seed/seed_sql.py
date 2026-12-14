import os
import random
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from db import BASE_DIR, SQLITE_PATH, sql_connect  # noqa: E402

random.seed(4400)

FIRST = ["Ava", "Liam", "Noah", "Emma", "Olivia", "Mia", "Ethan", "Sophia", "Lucas", "Isabella",
         "Mason", "Amelia", "Logan", "Harper", "Elijah", "Evelyn", "James", "Abigail", "Aiden", "Ella",
         "Priya", "Arjun", "Wei", "Mei", "Carlos", "Sofia", "Omar", "Layla", "Kenji", "Yuna"]
LAST = ["Patel", "Nguyen", "Smith", "Garcia", "Kim", "Johnson", "Chen", "Williams", "Brown", "Lopez",
        "Davis", "Martinez", "Lee", "Wilson", "Anderson", "Thomas", "Moore", "Jackson", "Shah", "Rossi"]
MAJORS = ["Computer Science", "Mechanical Eng.", "Business", "Biology", "Industrial Eng.",
          "Psychology", "Architecture", "Mathematics", "Electrical Eng.", "Public Policy"]

ORGANIZERS = [("Tech Society", "tech@campus.edu"), ("Outdoor Club", "outdoors@campus.edu"),
              ("Music Union", "music@campus.edu"), ("Career Center", "careers@campus.edu"),
              ("Film Collective", "film@campus.edu"), ("Wellness Office", "wellness@campus.edu"),
              ("Entrepreneurs Guild", "startup@campus.edu"), ("Cultural Council", "culture@campus.edu")]

VENUES = [("Student Center Ballroom", "Student Center", 400), ("Klaus Atrium", "Klaus Building", 250),
          ("Ferst Theater", "Arts Center", 600), ("Library Room 101", "Main Library", 60),
          ("CRC Gym B", "Recreation Center", 300), ("Tech Square Lab", "Tech Square", 80),
          ("Green Lawn", "Campus Green", 1000), ("Howey Lecture Hall", "Howey Physics", 180),
          ("Innovation Hub", "Engineering Center", 120), ("Cafe Commons", "Student Center", 90)]

CATEGORIES = ["Workshop", "Concert", "Career Fair", "Sports", "Film Screening",
              "Hackathon", "Wellness", "Networking"]

EVENT_TEMPLATES = {
    "Workshop": ["Intro to {x}", "{x} Hands-On Workshop", "Mastering {x}"],
    "Concert": ["{x} Night Live", "Acoustic {x} Sessions", "{x} Showcase"],
    "Career Fair": ["{x} Career Expo", "{x} Recruiting Day", "Meet {x} Employers"],
    "Sports": ["{x} Tournament", "Intramural {x} Finals", "{x} Pickup League"],
    "Film Screening": ["{x} Movie Marathon", "{x} Film Night", "Documentary: {x}"],
    "Hackathon": ["{x} Hack Weekend", "Build-a-thon: {x}", "{x} Code Sprint"],
    "Wellness": ["{x} Mindfulness Hour", "{x} Yoga Flow", "Stress Less: {x}"],
    "Networking": ["{x} Mixer", "Coffee Chat: {x}", "{x} Alumni Panel"],
}
TOPICS = ["Python", "Data Science", "Jazz", "Indie Rock", "Cloud", "AI", "Robotics", "Soccer",
          "Basketball", "Sci-Fi", "Startup", "FinTech", "Sustainability", "Design", "Climbing",
          "Chess", "Photography", "Healthcare", "Spring", "Winter", "Global", "Women in Tech"]


def main():
    if os.path.exists(SQLITE_PATH):
        os.remove(SQLITE_PATH)
    conn = sql_connect()
    with open(os.path.join(BASE_DIR, "sql", "schema.sql")) as f:
        conn.executescript(f.read())

    now = datetime.now().replace(second=0, microsecond=0)

    # users
    users = []
    used = set()
    while len(users) < 80:
        fn, ln = random.choice(FIRST), random.choice(LAST)
        email = f"{fn.lower()}.{ln.lower()}@campus.edu"
        if email in used:
            continue
        used.add(email)
        created = now - timedelta(days=random.randint(120, 700))
        users.append((f"{fn} {ln}", email, random.choice(MAJORS), created.strftime("%Y-%m-%d %H:%M")))
    conn.executemany("INSERT INTO users(name,email,major,created_at) VALUES (?,?,?,?)", users)
    conn.executemany("INSERT INTO organizers(name,contact_email) VALUES (?,?)", ORGANIZERS)
    conn.executemany("INSERT INTO venues(name,building,capacity) VALUES (?,?,?)", VENUES)
    conn.executemany("INSERT INTO categories(name) VALUES (?)", [(c,) for c in CATEGORIES])

    # events: spread from 100 days ago to 90 days ahead
    events = []
    titles = set()
    while len(events) < 90:
        cat_id = random.randint(1, len(CATEGORIES))
        cat = CATEGORIES[cat_id - 1]
        title = random.choice(EVENT_TEMPLATES[cat]).format(x=random.choice(TOPICS))
        if title in titles:
            continue
        titles.add(title)
        venue_id = random.randint(1, len(VENUES))
        vcap = VENUES[venue_id - 1][2]
        cap = random.randint(max(10, vcap // 10), min(vcap, 120))
        start = now + timedelta(days=random.randint(-100, 90), hours=random.choice([0, 2, 4, 6]))
        start = start.replace(hour=random.choice([10, 12, 14, 17, 18, 19]), minute=random.choice([0, 30]))
        price = random.choice([0, 0, 0, 5, 10, 15, 20, 25])
        desc = f"A {cat.lower()} event about {title.split()[-1]} hosted on campus. Open to all students."
        events.append((title, desc, random.randint(1, len(ORGANIZERS)), venue_id, cat_id,
                       start.strftime("%Y-%m-%d %H:%M"), cap, price))
    conn.executemany("""INSERT INTO events(title,description,org_id,venue_id,category_id,start_time,capacity,price)
                        VALUES (?,?,?,?,?,?,?,?)""", events)

    # registrations: each event filled to a random fraction of capacity
    regs = []
    for eid, ev in enumerate(events, start=1):
        start = datetime.strptime(ev[5], "%Y-%m-%d %H:%M")
        cap, price = ev[6], ev[7]
        n = int(cap * random.uniform(0.15, 1.0))
        attendees = random.sample(range(1, len(users) + 1), min(n, len(users)))
        for uid in attendees:
            reg_time = start - timedelta(days=random.randint(1, 40), minutes=random.randint(0, 1440))
            if reg_time > now:
                reg_time = now - timedelta(minutes=random.randint(1, 5000))
            regs.append((uid, eid, reg_time.strftime("%Y-%m-%d %H:%M"), price))
    conn.executemany("INSERT INTO registrations(user_id,event_id,registered_at,ticket_price) VALUES (?,?,?,?)", regs)
    conn.commit()

    for t in ["users", "organizers", "venues", "categories", "events", "registrations"]:
        print(f"{t:14s} {conn.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0]}")
    conn.close()
    print(f"SQLite database created at {SQLITE_PATH}")


if __name__ == "__main__":
    main()
