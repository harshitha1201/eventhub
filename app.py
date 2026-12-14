from datetime import datetime, timedelta

from flask import Flask, flash, g, redirect, render_template, request, session, url_for
from pymongo import ASCENDING, DESCENDING

from db import mongo_db, sql_connect

app = Flask(__name__)
app.secret_key = "cs4400-phase4-dev-key"

FMT = "%Y-%m-%d %H:%M"


# --------------------------------------------------------------------------- helpers
def db():
    if "db" not in g:
        g.db = sql_connect()
    return g.db


@app.teardown_appcontext
def close_db(_exc):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def q(sql, args=(), one=False):
    cur = db().execute(sql, args)
    rows = cur.fetchall()
    return (rows[0] if rows else None) if one else rows


def now_str():
    return datetime.now().strftime(FMT)


def current_user_id():
    return session.get("user_id")


def log_activity(action, event_id=None, metadata=None):
    doc = {"user_id": current_user_id(), "action": action, "ts": datetime.now()}
    if event_id is not None:
        doc["event_id"] = event_id
    if metadata:
        doc["metadata"] = metadata
    try:
        mongo_db().activity_logs.insert_one(doc)
    except Exception as e:  # app keeps working if Mongo is momentarily down
        app.logger.warning("activity log failed: %s", e)


def ratings_for(event_ids):
    if not event_ids:
        return {}
    pipeline = [
        {"$match": {"event_id": {"$in": list(event_ids)}}},
        {"$group": {"_id": "$event_id", "avg": {"$avg": "$rating"}, "n": {"$sum": 1}}},
    ]
    return {r["_id"]: r for r in mongo_db().reviews.aggregate(pipeline)}


@app.before_request
def ensure_user():
    if "user_id" not in session:
        first = q("SELECT user_id FROM users ORDER BY user_id LIMIT 1", one=True)
        if first:
            session["user_id"] = first["user_id"]


@app.context_processor
def inject_globals():
    uid = current_user_id()
    return {
        "all_users": q("SELECT user_id, name FROM users ORDER BY name"),
        "current_user": q("SELECT * FROM users WHERE user_id=?", (uid,), one=True) if uid else None,
        "now": now_str(),
    }


@app.post("/switch-user")
def switch_user():
    session["user_id"] = int(request.form["user_id"])
    flash("Switched user.", "info")
    return redirect(request.referrer or url_for("browse"))


# --------------------------------------------------------------------------- browse / search
SORTS = {
    "date": "e.start_time ASC",
    "popular": "registered DESC",
    "price": "e.price ASC, e.start_time ASC",
    "fill": "(1.0*COUNT(r.reg_id)/e.capacity) DESC",
}


@app.get("/")
def browse():
    f = {k: request.args.get(k, "").strip() for k in ("q", "category", "org", "start", "end", "sort", "when")}
    where, args = [], []
    if f["q"]:
        where.append("(e.title LIKE ? OR e.description LIKE ?)")
        args += [f"%{f['q']}%"] * 2
    if f["category"]:
        where.append("e.category_id = ?"); args.append(f["category"])
    if f["org"]:
        where.append("e.org_id = ?"); args.append(f["org"])
    if f["start"]:
        where.append("date(e.start_time) >= date(?)"); args.append(f["start"])
    if f["end"]:
        where.append("date(e.start_time) <= date(?)"); args.append(f["end"])
    if f["when"] == "upcoming":
        where.append("e.start_time >= ?"); args.append(now_str())
    elif f["when"] == "past":
        where.append("e.start_time < ?"); args.append(now_str())
    order = SORTS.get(f["sort"], SORTS["date"])

    sql = f"""
        SELECT e.event_id, e.title, e.start_time, e.capacity, e.price,
               v.name AS venue, c.name AS category, o.name AS organizer,
               COUNT(r.reg_id) AS registered
        FROM events e
        JOIN venues v      ON v.venue_id = e.venue_id
        JOIN categories c  ON c.category_id = e.category_id
        JOIN organizers o  ON o.org_id = e.org_id
        LEFT JOIN registrations r ON r.event_id = e.event_id
        {"WHERE " + " AND ".join(where) if where else ""}
        GROUP BY e.event_id
        ORDER BY {order}
    """
    events = q(sql, args)
    ratings = ratings_for([e["event_id"] for e in events])
    if f["q"]:
        log_activity("search", metadata={"query": f["q"], "results": len(events)})
    return render_template("browse.html", events=events, ratings=ratings, f=f,
                           categories=q("SELECT * FROM categories ORDER BY name"),
                           organizers=q("SELECT * FROM organizers ORDER BY name"))


# --------------------------------------------------------------------------- event detail
def get_event(event_id):
    return q("""
        SELECT e.*, v.name AS venue, v.building, v.capacity AS venue_capacity,
               c.name AS category, o.name AS organizer, o.contact_email,
               (SELECT COUNT(*) FROM registrations r WHERE r.event_id = e.event_id) AS registered,
               (SELECT COALESCE(SUM(ticket_price),0) FROM registrations r WHERE r.event_id = e.event_id) AS revenue
        FROM events e
        JOIN venues v ON v.venue_id = e.venue_id
        JOIN categories c ON c.category_id = e.category_id
        JOIN organizers o ON o.org_id = e.org_id
        WHERE e.event_id = ?""", (event_id,), one=True)


@app.get("/events/<int:event_id>")
def event_detail(event_id):
    ev = get_event(event_id)
    if not ev:
        flash("Event not found.", "error")
        return redirect(url_for("browse"))
    uid = current_user_id()
    is_registered = q("SELECT 1 FROM registrations WHERE user_id=? AND event_id=?", (uid, event_id), one=True) is not None

    tag = request.args.get("tag", "").strip()
    rq = {"event_id": event_id}
    if tag:
        rq["tags"] = tag
    reviews = list(mongo_db().reviews.find(rq).sort("created_at", DESCENDING).limit(20))
    summary = ratings_for([event_id]).get(event_id)
    tag_counts = list(mongo_db().reviews.aggregate([
        {"$match": {"event_id": event_id}}, {"$unwind": "$tags"},
        {"$group": {"_id": "$tags", "n": {"$sum": 1}}}, {"$sort": {"n": -1}}, {"$limit": 8}]))
    dist = {d["_id"]: d["n"] for d in mongo_db().reviews.aggregate([
        {"$match": {"event_id": event_id}}, {"$group": {"_id": "$rating", "n": {"$sum": 1}}}])}

    attendees = q("""SELECT u.name, u.major, r.registered_at FROM registrations r
                     JOIN users u ON u.user_id = r.user_id WHERE r.event_id=?
                     ORDER BY r.registered_at DESC LIMIT 10""", (event_id,))
    log_activity("view_event", event_id)
    can_review = is_registered and ev["start_time"] < now_str()
    return render_template("event_detail.html", ev=ev, is_registered=is_registered, reviews=reviews,
                           summary=summary, tag_counts=tag_counts, tag=tag, can_review=can_review,
                           dist=[dist.get(i, 0) for i in range(1, 6)], attendees=attendees)


@app.post("/events/<int:event_id>/register")
def register(event_id):
    ev = get_event(event_id)
    uid = current_user_id()
    if ev is None:
        flash("Event not found.", "error")
    elif ev["start_time"] < now_str():
        flash("This event has already happened.", "error")
    elif ev["registered"] >= ev["capacity"]:
        flash("Sorry, this event is full.", "error")
    else:
        try:
            db().execute("INSERT INTO registrations(user_id, event_id, registered_at, ticket_price) VALUES (?,?,?,?)",
                         (uid, event_id, now_str(), ev["price"]))
            db().commit()
            log_activity("register", event_id, {"source": "event_page"})
            flash("You're registered!", "success")
        except Exception:
            flash("You are already registered for this event.", "error")
    return redirect(url_for("event_detail", event_id=event_id))


@app.post("/events/<int:event_id>/cancel")
def cancel(event_id):
    cur = db().execute("DELETE FROM registrations WHERE user_id=? AND event_id=?", (current_user_id(), event_id))
    db().commit()
    if cur.rowcount:
        log_activity("cancel_registration", event_id)
        flash("Registration cancelled.", "info")
    return redirect(request.referrer or url_for("event_detail", event_id=event_id))


@app.post("/events/<int:event_id>/review")
def post_review(event_id):
    uid = current_user_id()
    ev = get_event(event_id)
    reg = q("SELECT 1 FROM registrations WHERE user_id=? AND event_id=?", (uid, event_id), one=True)
    if not ev or not reg or ev["start_time"] >= now_str():
        flash("You can only review past events you registered for.", "error")
        return redirect(url_for("event_detail", event_id=event_id))
    try:
        rating = int(request.form.get("rating", 0))
        assert 1 <= rating <= 5
    except Exception:
        flash("Rating must be between 1 and 5.", "error")
        return redirect(url_for("event_detail", event_id=event_id))
    user = q("SELECT name FROM users WHERE user_id=?", (uid,), one=True)
    tags = [t.strip().lower().replace(" ", "-") for t in request.form.get("tags", "").split(",") if t.strip()]
    doc = {"event_id": event_id, "user_id": uid, "user_name": user["name"], "rating": rating,
           "comment": request.form.get("comment", "").strip(), "tags": tags, "created_at": datetime.now()}
    if request.form.get("would_recommend"):
        doc["would_recommend"] = True
    mongo_db().reviews.insert_one(doc)
    log_activity("post_review", event_id, {"rating": rating})
    flash("Thanks for your review!", "success")
    return redirect(url_for("event_detail", event_id=event_id))


# --------------------------------------------------------------------------- create / edit / delete events
def form_lookups():
    return dict(organizers=q("SELECT * FROM organizers ORDER BY name"),
                venues=q("SELECT * FROM venues ORDER BY name"),
                categories=q("SELECT * FROM categories ORDER BY name"))


def read_event_form():
    fm = request.form
    data = {
        "title": fm.get("title", "").strip(),
        "description": fm.get("description", "").strip(),
        "org_id": int(fm["org_id"]), "venue_id": int(fm["venue_id"]), "category_id": int(fm["category_id"]),
        "start_time": fm.get("start_time", "").replace("T", " ")[:16],
        "capacity": int(fm.get("capacity", 0) or 0),
        "price": float(fm.get("price", 0) or 0),
    }
    errors = []
    if not data["title"]:
        errors.append("Title is required.")
    try:
        datetime.strptime(data["start_time"], FMT)
    except ValueError:
        errors.append("Start time is invalid.")
    venue = q("SELECT capacity FROM venues WHERE venue_id=?", (data["venue_id"],), one=True)
    if data["capacity"] <= 0:
        errors.append("Capacity must be positive.")
    elif venue and data["capacity"] > venue["capacity"]:
        errors.append(f"Capacity exceeds the venue's limit of {venue['capacity']}.")
    if data["price"] < 0:
        errors.append("Price cannot be negative.")
    return data, errors


@app.route("/events/new", methods=["GET", "POST"])
def event_new():
    if request.method == "POST":
        data, errors = read_event_form()
        if not errors:
            cur = db().execute("""INSERT INTO events(title,description,org_id,venue_id,category_id,start_time,capacity,price)
                                  VALUES (:title,:description,:org_id,:venue_id,:category_id,:start_time,:capacity,:price)""", data)
            db().commit()
            log_activity("create_event", cur.lastrowid)
            flash("Event created.", "success")
            return redirect(url_for("event_detail", event_id=cur.lastrowid))
        for e in errors:
            flash(e, "error")
        return render_template("event_form.html", ev=data, mode="new", **form_lookups())
    default = {"start_time": (datetime.now() + timedelta(days=7)).strftime("%Y-%m-%dT18:00"), "capacity": 50, "price": 0}
    return render_template("event_form.html", ev=default, mode="new", **form_lookups())


@app.route("/events/<int:event_id>/edit", methods=["GET", "POST"])
def event_edit(event_id):
    ev = get_event(event_id)
    if not ev:
        return redirect(url_for("browse"))
    if request.method == "POST":
        data, errors = read_event_form()
        if data["capacity"] < ev["registered"]:
            errors.append(f"Capacity cannot be below current registrations ({ev['registered']}).")
        if not errors:
            data["event_id"] = event_id
            db().execute("""UPDATE events SET title=:title, description=:description, org_id=:org_id, venue_id=:venue_id,
                            category_id=:category_id, start_time=:start_time, capacity=:capacity, price=:price
                            WHERE event_id=:event_id""", data)
            db().commit()
            log_activity("edit_event", event_id)
            flash("Event updated.", "success")
            return redirect(url_for("event_detail", event_id=event_id))
        for e in errors:
            flash(e, "error")
        data["event_id"] = event_id
        return render_template("event_form.html", ev=data, mode="edit", **form_lookups())
    data = dict(ev)
    data["start_time"] = ev["start_time"].replace(" ", "T")
    return render_template("event_form.html", ev=data, mode="edit", **form_lookups())


@app.post("/events/<int:event_id>/delete")
def event_delete(event_id):
    db().execute("DELETE FROM events WHERE event_id=?", (event_id,))  # registrations cascade
    db().commit()
    removed = mongo_db().reviews.delete_many({"event_id": event_id}).deleted_count
    log_activity("delete_event", event_id, {"reviews_removed": removed})
    flash(f"Event deleted (registrations cascaded, {removed} reviews removed from MongoDB).", "info")
    return redirect(url_for("browse"))


# --------------------------------------------------------------------------- my page
@app.get("/me")
def my_page():
    uid = current_user_id()
    regs = q("""
        SELECT e.event_id, e.title, e.start_time, v.name AS venue, c.name AS category,
               o.name AS organizer, r.ticket_price, r.registered_at
        FROM registrations r
        JOIN events e     ON e.event_id = r.event_id
        JOIN venues v     ON v.venue_id = e.venue_id
        JOIN categories c ON c.category_id = e.category_id
        JOIN organizers o ON o.org_id = e.org_id
        WHERE r.user_id = ?
        ORDER BY e.start_time DESC""", (uid,))
    stats = q("""SELECT COUNT(*) AS n, COALESCE(SUM(ticket_price),0) AS spent,
                        SUM(CASE WHEN e.start_time >= ? THEN 1 ELSE 0 END) AS upcoming
                 FROM registrations r JOIN events e ON e.event_id = r.event_id WHERE r.user_id=?""",
              (now_str(), uid), one=True)
    fav = q("""SELECT c.name, COUNT(*) AS n FROM registrations r
               JOIN events e ON e.event_id=r.event_id JOIN categories c ON c.category_id=e.category_id
               WHERE r.user_id=? GROUP BY c.category_id ORDER BY n DESC LIMIT 1""", (uid,), one=True)

    action = request.args.get("action", "")
    aq = {"user_id": uid}
    if action:
        aq["action"] = action
    activity = list(mongo_db().activity_logs.find(aq).sort("ts", DESCENDING).limit(25))
    titles = {r["event_id"]: r["title"] for r in q("SELECT event_id, title FROM events")}
    my_reviews = list(mongo_db().reviews.find({"user_id": uid}).sort("created_at", DESCENDING).limit(10))
    return render_template("me.html", regs=regs, stats=stats, fav=fav, activity=activity, titles=titles,
                           action=action, my_reviews=my_reviews)


# --------------------------------------------------------------------------- dashboard
@app.get("/dashboard")
def dashboard():
    today = datetime.now().date()
    start = request.args.get("start") or (today - timedelta(days=120)).isoformat()
    end = request.args.get("end") or (today + timedelta(days=90)).isoformat()
    org = request.args.get("org", "")
    min_reviews = int(request.args.get("min_reviews") or 20)
    org_clause, org_args = ("AND e.org_id = ?", [org]) if org else ("", [])

    # (1) registrations + revenue by category within date range  [registrations, events, categories]
    by_cat = q(f"""
        SELECT c.name, COUNT(r.reg_id) AS regs, COALESCE(SUM(r.ticket_price),0) AS revenue
        FROM categories c
        LEFT JOIN events e ON e.category_id = c.category_id {org_clause}
        LEFT JOIN registrations r ON r.event_id = e.event_id
             AND date(r.registered_at) BETWEEN date(?) AND date(?)
        GROUP BY c.category_id ORDER BY regs DESC""", org_args + [start, end])

    # (2) weekly registration timeline  [registrations, events]
    timeline = q(f"""
        SELECT strftime('%Y-%m-%d', r.registered_at, 'weekday 0', '-6 days') AS week, COUNT(*) AS regs
        FROM registrations r JOIN events e ON e.event_id = r.event_id
        WHERE date(r.registered_at) BETWEEN date(?) AND date(?) {org_clause}
        GROUP BY week ORDER BY week""", [start, end] + org_args)

    # (3) top events by fill rate  [events, venues, organizers, registrations]
    top_events = q(f"""
        SELECT e.event_id, e.title, o.name AS organizer, v.name AS venue, e.capacity,
               COUNT(r.reg_id) AS regs, ROUND(100.0 * COUNT(r.reg_id) / e.capacity, 1) AS fill
        FROM events e
        JOIN venues v ON v.venue_id = e.venue_id
        JOIN organizers o ON o.org_id = e.org_id
        LEFT JOIN registrations r ON r.event_id = e.event_id
        WHERE date(e.start_time) BETWEEN date(?) AND date(?) {org_clause}
        GROUP BY e.event_id ORDER BY fill DESC, regs DESC LIMIT 10""", [start, end] + org_args)

    # (4) organizer leaderboard with RANK() window function  [organizers, events, registrations]
    leaderboard = q("""
        SELECT name, events, regs, revenue,
               RANK() OVER (ORDER BY revenue DESC) AS rnk
        FROM (
            SELECT o.name, COUNT(DISTINCT e.event_id) AS events, COUNT(r.reg_id) AS regs,
                   COALESCE(SUM(r.ticket_price),0) AS revenue
            FROM organizers o
            LEFT JOIN events e ON e.org_id = o.org_id AND date(e.start_time) BETWEEN date(?) AND date(?)
            LEFT JOIN registrations r ON r.event_id = e.event_id
            GROUP BY o.org_id)
        ORDER BY rnk""", (start, end))

    # (5) NoSQL: top-rated events (aggregation) + tag frequency
    top_rated = list(mongo_db().reviews.aggregate([
        {"$group": {"_id": "$event_id", "avg": {"$avg": "$rating"}, "n": {"$sum": 1}}},
        {"$match": {"n": {"$gte": min_reviews}}},
        {"$sort": {"avg": -1, "n": -1}}, {"$limit": 10}]))
    titles = {r["event_id"]: r["title"] for r in q("SELECT event_id, title FROM events")}
    top_rated = [dict(r, title=titles.get(r["_id"], f"Event #{r['_id']}")) for r in top_rated if r["_id"] in titles]
    tags = list(mongo_db().reviews.aggregate([
        {"$unwind": "$tags"}, {"$group": {"_id": "$tags", "n": {"$sum": 1}}}, {"$sort": {"n": -1}}, {"$limit": 12}]))

    totals = q(f"""SELECT COUNT(r.reg_id) AS regs, COALESCE(SUM(r.ticket_price),0) AS revenue,
                          COUNT(DISTINCT r.user_id) AS users
                   FROM registrations r JOIN events e ON e.event_id=r.event_id
                   WHERE date(r.registered_at) BETWEEN date(?) AND date(?) {org_clause}""", [start, end] + org_args, one=True)
    review_total = mongo_db().reviews.estimated_document_count()

    return render_template("dashboard.html", start=start, end=end, org=org, min_reviews=min_reviews,
                           organizers=q("SELECT * FROM organizers ORDER BY name"),
                           by_cat=[dict(r) for r in by_cat], timeline=[dict(r) for r in timeline],
                           top_events=top_events, leaderboard=leaderboard, top_rated=top_rated,
                           tags=tags, totals=totals, review_total=review_total)


def plan_stages(plan, out=None):
    """Collect stage names from a (possibly nested) winning plan."""
    out = [] if out is None else out
    if isinstance(plan, dict):
        if "stage" in plan:
            extra = f" ({plan['indexName']})" if "indexName" in plan else ""
            out.append(plan["stage"] + extra)
        for k in ("inputStage", "queryPlan", "child"):
            if k in plan:
                plan_stages(plan[k], out)
        for s in plan.get("inputStages", []):
            plan_stages(s, out)
    return out


def explain_find(coll, flt, sort, hint):
    cmd = {"explain": {"find": coll, "filter": flt, "sort": sort, "limit": 20, "hint": hint},
           "verbosity": "executionStats"}
    res = mongo_db().command(cmd)
    st = res.get("executionStats", {})
    stages = plan_stages(res.get("queryPlanner", {}).get("winningPlan", {}))
    return {
        "stages": " → ".join(reversed(stages)),
        "has_sort": any(s.split(" ")[0] == "SORT" for s in stages),
        "nReturned": st.get("nReturned"),
        "keys": st.get("totalKeysExamined"),
        "docs": st.get("totalDocsExamined"),
        "ms": st.get("executionTimeMillis"),
    }


@app.get("/index-demo")
def index_demo():
    pattern = request.args.get("pattern", "reviews")
    value = request.args.get("value", "")
    mdb = mongo_db()
    if pattern == "activity":
        coll, idx, key = "activity_logs", "user_timeline", "user_id"
        flt = {"user_id": int(value or current_user_id())}
        sort = {"ts": -1}
        desc = "Activity timeline for one user, newest first (My Activity page)."
    elif pattern == "tags":
        coll, idx, key = "reviews", "tags_multikey", "tags"
        flt = {"tags": value or "free-food"}
        sort = {"_id": 1}
        desc = "Reviews containing a given tag (multikey index on an array field)."
    else:
        coll, idx, key = "reviews", "event_recent_reviews", "event_id"
        if not value:
            top = list(mdb.reviews.aggregate([{"$group": {"_id": "$event_id", "n": {"$sum": 1}}},
                                              {"$sort": {"n": -1}}, {"$limit": 1}]))
            value = str(top[0]["_id"]) if top else "1"
        flt = {"event_id": int(value)}
        sort = {"created_at": -1}
        desc = "20 most recent reviews for one event (Event page)."
    value = str(list(flt.values())[0])
    error = None
    with_idx = without_idx = None
    try:
        with_idx = explain_find(coll, flt, sort, idx)
        without_idx = explain_find(coll, flt, sort, {"$natural": 1})
    except Exception as e:
        error = str(e)
    indexes = {c: mdb[c].index_information() for c in ("reviews", "activity_logs")}
    counts = {c: mdb[c].estimated_document_count() for c in ("reviews", "activity_logs")}
    return render_template("index_demo.html", pattern=pattern, value=value, flt=flt, sort=sort, desc=desc,
                           coll=coll, idx=idx, key=key, with_idx=with_idx, without_idx=without_idx,
                           indexes=indexes, counts=counts, error=error)


if __name__ == "__main__":
    app.run(debug=True, port=5000)
