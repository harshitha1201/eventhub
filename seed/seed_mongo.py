import os
import random
import sys
from datetime import datetime, timedelta

from pymongo import ASCENDING, DESCENDING

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from db import mongo_db, sql_connect  # noqa: E402

random.seed(4401)

TAGS = ["well-organized", "crowded", "great-speaker", "free-food", "too-long", "beginner-friendly",
        "networking", "fun", "informative", "good-venue", "bad-audio", "would-return", "late-start"]
COMMENTS = {
    5: ["Absolutely loved it!", "Best event this semester.", "Fantastic, would go again."],
    4: ["Really good, a few small issues.", "Great content and nice people.", "Worth the time."],
    3: ["It was okay.", "Decent but could be better organized.", "Average experience."],
    2: ["Not what I expected.", "Too crowded and started late.", "Content was thin."],
    1: ["Disappointing.", "Poorly organized.", "Would not recommend."],
}
ACTIONS = ["view_event", "search", "register", "cancel_registration", "post_review"]
REVIEW_RATE = 0.6  # share of attendees of a past event who leave a review


def create_indexes(db):
    db.reviews.create_index([("event_id", ASCENDING), ("created_at", DESCENDING)], name="event_recent_reviews")
    db.reviews.create_index([("tags", ASCENDING)], name="tags_multikey")
    db.activity_logs.create_index([("user_id", ASCENDING), ("ts", DESCENDING)], name="user_timeline")


def main():
    db = mongo_db()
    db.reviews.drop()
    db.activity_logs.drop()

    conn = sql_connect()
    now = datetime.now()
    now_str = now.strftime("%Y-%m-%d %H:%M")

    past_events = conn.execute(
        "SELECT event_id FROM events WHERE start_time < ?", (now_str,)
    ).fetchall()
    user_ids = [r["user_id"] for r in conn.execute("SELECT user_id FROM users")]
    all_events = [r["event_id"] for r in conn.execute("SELECT event_id FROM events")]

    # Only users who actually registered for a past event can review it (one review per user per event).
    attended = conn.execute("""
        SELECT r.user_id, u.name, r.event_id, e.start_time
        FROM registrations r
        JOIN events e ON e.event_id = r.event_id
        JOIN users  u ON u.user_id  = r.user_id
        WHERE e.start_time < ?""", (now_str,)).fetchall()
    conn.close()

    # Each past event gets a "quality" so ratings cluster realistically.
    quality = {e["event_id"]: random.uniform(2.2, 4.8) for e in past_events}

    reviews = []
    for row in attended:
        if random.random() > REVIEW_RATE:
            continue
        start = datetime.strptime(row["start_time"], "%Y-%m-%d %H:%M")
        rating = max(1, min(5, round(random.gauss(quality[row["event_id"]], 0.9))))
        doc = {
            "event_id": row["event_id"],
            "user_id": row["user_id"],
            "user_name": row["name"],
            "rating": rating,
            "comment": random.choice(COMMENTS[rating]),
            "tags": random.sample(TAGS, random.randint(0, 3)),
            "created_at": min(now, start + timedelta(hours=random.randint(2, 24 * 20))),
        }
        # schema flexibility: only some reviews carry extra fields
        if random.random() < 0.25:
            doc["photos"] = [f"photo_{random.randint(1000, 9999)}.jpg" for _ in range(random.randint(1, 3))]
        if random.random() < 0.3:
            doc["would_recommend"] = rating >= 4
        reviews.append(doc)
    if reviews:
        db.reviews.insert_many(reviews)

    logs = []
    for _ in range(25000):
        action = random.choice(ACTIONS)
        ts = now - timedelta(minutes=random.randint(1, 60 * 24 * 120))
        log = {"user_id": random.choice(user_ids), "action": action, "ts": ts}
        if action == "search":
            log["metadata"] = {"query": random.choice(["ai", "jazz", "career", "yoga", "hack", "film"]),
                               "results": random.randint(0, 15)}
        else:
            log["event_id"] = random.choice(all_events)
            if action == "register":
                log["metadata"] = {"source": random.choice(["browse", "search", "dashboard"])}
            if action == "post_review":
                log["metadata"] = {"rating": random.randint(1, 5)}
        logs.append(log)
    db.activity_logs.insert_many(logs)

    create_indexes(db)

    print("reviews       ", db.reviews.count_documents({}))
    print("activity_logs ", db.activity_logs.count_documents({}))
    print("indexes (reviews):      ", list(db.reviews.index_information().keys()))
    print("indexes (activity_logs):", list(db.activity_logs.index_information().keys()))


if __name__ == "__main__":
    main()