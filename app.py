import os, sqlite3, math, smtplib, ssl
from email.message import EmailMessage
from html import escape
from datetime import datetime, timedelta
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify, g
from werkzeug.security import generate_password_hash, check_password_hash

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(BASE_DIR, ".env"))
except ImportError:
    pass  # Environment variables can also be configured directly by the host OS.
DB_PATH = os.path.join(BASE_DIR, "instance", "carpooling.db")
os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-only-change-this-secret-key")
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax")
app.config["DATABASE"] = DB_PATH
app.permanent_session_lifetime = timedelta(days=7)

def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db

@app.teardown_appcontext
def close_db(error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()

def init_db():
    db = sqlite3.connect(DB_PATH)
    db.execute("PRAGMA foreign_keys = ON")
    db.executescript("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        email TEXT NOT NULL UNIQUE,
        phone TEXT,
        password_hash TEXT NOT NULL,
        role TEXT NOT NULL DEFAULT 'user' CHECK(role IN ('user','admin')),
        status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','inactive')),
        created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS rides (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        driver_id INTEGER NOT NULL,
        source TEXT NOT NULL,
        destination TEXT NOT NULL,
        route TEXT NOT NULL,
        departure TEXT NOT NULL,
        total_seats INTEGER NOT NULL,
        available_seats INTEGER NOT NULL,
        distance_km REAL NOT NULL,
        cost_per_km REAL NOT NULL,
        notes TEXT,
        max_detour_km REAL NOT NULL DEFAULT 5.0,
        departure_flex_min INTEGER NOT NULL DEFAULT 45,
        status TEXT NOT NULL DEFAULT 'active',
        created_at TEXT NOT NULL,
        FOREIGN KEY(driver_id) REFERENCES users(id)
    );
    CREATE TABLE IF NOT EXISTS bookings (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ride_id INTEGER NOT NULL,
        passenger_id INTEGER NOT NULL,
        pickup TEXT NOT NULL,
        dropoff TEXT NOT NULL,
        seats INTEGER NOT NULL,
        detour_km REAL NOT NULL,
        shared_km REAL NOT NULL,
        time_gap_min REAL NOT NULL DEFAULT 0,
        passenger_departure TEXT,
        fare REAL NOT NULL,
        status TEXT NOT NULL DEFAULT 'confirmed',
        booked_at TEXT NOT NULL,
        FOREIGN KEY(ride_id) REFERENCES rides(id),
        FOREIGN KEY(passenger_id) REFERENCES users(id)
    );
    CREATE TABLE IF NOT EXISTS transactions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        booking_id INTEGER NOT NULL,
        payer_id INTEGER NOT NULL,
        payee_id INTEGER NOT NULL,
        amount REAL NOT NULL,
        payment_method TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'completed',
        transaction_ref TEXT NOT NULL,
        created_at TEXT NOT NULL,
        FOREIGN KEY(booking_id) REFERENCES bookings(id),
        FOREIGN KEY(payer_id) REFERENCES users(id),
        FOREIGN KEY(payee_id) REFERENCES users(id)
    );
    """)
    # Default administrator account. Change this password before deployment.
    admin = db.execute("SELECT id FROM users WHERE email=?", ("admin@carpool.com",)).fetchone()
    if not admin:
        db.execute("""INSERT INTO users(name,email,phone,password_hash,role,status,created_at)
                      VALUES(?,?,?,?,?,?,?)""",
                   ("System Administrator", "admin@carpool.com", "0000000000",
                    generate_password_hash("Admin@123"), "admin", "active",
                    datetime.now().isoformat(timespec="seconds")))
    db.commit()
    db.close()

# Initialize the SQLite schema during application import as well as when run directly.
# This makes registration/login work with both `python app.py` and `flask run` / WSGI.
init_db()

# Backward-compatible migration for databases created by earlier project versions.
def migrate_db():
    db = sqlite3.connect(DB_PATH)
    cols = {row[1] for row in db.execute("PRAGMA table_info(bookings)").fetchall()}
    if "responded_at" not in cols:
        db.execute("ALTER TABLE bookings ADD COLUMN responded_at TEXT")
    if "time_gap_min" not in cols:
        db.execute("ALTER TABLE bookings ADD COLUMN time_gap_min REAL NOT NULL DEFAULT 0")
    if "passenger_departure" not in cols:
        db.execute("ALTER TABLE bookings ADD COLUMN passenger_departure TEXT")
    ride_cols = {row[1] for row in db.execute("PRAGMA table_info(rides)").fetchall()}
    if "max_detour_km" not in ride_cols:
        db.execute("ALTER TABLE rides ADD COLUMN max_detour_km REAL NOT NULL DEFAULT 5.0")
    if "departure_flex_min" not in ride_cols:
        db.execute("ALTER TABLE rides ADD COLUMN departure_flex_min INTEGER NOT NULL DEFAULT 45")
    # Older installations marked every booking confirmed immediately. Keep their
    # historical records intact; new requests use the pending approval workflow.
    db.commit(); db.close()

migrate_db()

@app.context_processor
def inject_map_config():
    return {"google_maps_api_key": os.environ.get("GOOGLE_MAPS_API_KEY", "")}


def send_booking_email(recipient, subject, heading, message, details=None):
    """Send a transactional booking email. SMTP is optional and configured by environment."""
    host = "smtp.gmail.com"
    sender = "vadde.seetha@gmail.com"
    username = "vadde.seetha@gmail.com"
    password = "rfby erom ubfa eirn"
    if not host or not sender:
        return False, "SMTP is not configured"
    if not recipient:
        return False, "Rider email address is missing"
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = subject, sender, recipient
    details = details or {}
    plain = heading + "\n\n" + message + "\n\n" + "\n".join(f"{k}: {v}" for k,v in details.items())
    msg.set_content(plain + "\n\nIntelliPool – Shared journeys, smarter routes.")
    rows = "".join(f"<tr><td style='padding:9px;color:#a29fc9'>{escape(str(k))}</td><td style='padding:9px;font-weight:700'>{escape(str(v))}</td></tr>" for k,v in details.items())
    msg.add_alternative(f"""<!doctype html><html><body style="margin:0;background:#0a0820;padding:28px;font-family:Arial;color:#f2f0ff">
    <div style="max-width:600px;margin:auto;background:#14112f;border:1px solid #39315f;border-radius:20px;overflow:hidden">
    <div style="padding:24px;background:linear-gradient(135deg,#7c5cff,#22d3ee);font-size:22px;font-weight:800;color:white">IntelliPool</div>
    <div style="padding:28px"><h2>{escape(heading)}</h2><p style="color:#c8c3e8;line-height:1.7">{escape(message)}</p>
    <table style="width:100%;border-collapse:collapse">{rows}</table><p style="margin-top:24px;color:#a29fc9;font-size:12px">Automated IntelliPool notification.</p></div></div></body></html>""", subtype="html")
    port = 587
    timeout = 15
    try:
        use_ssl = os.environ.get("MAIL_USE_SSL", "").lower() in ("1","true","yes") or port == 465
        if use_ssl:
            with smtplib.SMTP_SSL(host, port, timeout=timeout, context=ssl.create_default_context()) as server:
                if username: server.login(username, password)
                server.send_message(msg)
        else:
            with smtplib.SMTP(host, port, timeout=timeout) as server:
                server.ehlo()
                if os.environ.get("MAIL_USE_TLS", "true").lower() in ("1","true","yes"):
                    server.starttls(context=ssl.create_default_context()); server.ehlo()
                if username: server.login(username, password)
                server.send_message(msg)
        return True, "sent"
    except Exception as exc:
        app.logger.exception("Booking email delivery failed")
        return False, str(exc)

def notify_booking_request(email, name, booking_id, ride, pickup, dropoff, departure, seats):
    return send_booking_email(email, f"IntelliPool booking request #{booking_id} received",
        "Your booking request has been received",
        f"Hi {name}, your request has been sent to the driver. It is pending until the driver accepts it.",
        {"Booking ID": f"#{booking_id}", "Route": f"{ride['source']} → {ride['destination']}",
         "Pickup": pickup, "Drop-off": dropoff, "Departure": departure.replace("T"," "),
         "Seats requested": seats, "Status": "Pending driver approval"})

def notify_booking_accepted(email, name, booking_id, booking, departure):
    return send_booking_email(email, f"IntelliPool booking #{booking_id} accepted",
        "Your ride is confirmed!",
        f"Hi {name}, the driver accepted your booking. Your shared ride is now confirmed.",
        {"Booking ID": f"#{booking_id}", "Route": f"{booking['source']} → {booking['destination']}",
         "Pickup": booking["pickup"], "Drop-off": booking["dropoff"],
         "Departure": departure.replace("T"," "), "Seats confirmed": booking["seats"],
         "Fare share": f"₹{float(booking['fare']):.2f}", "Status": "Confirmed"})

def login_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        if not session.get("user_id"):
            flash("Please log in to continue.", "warning")
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapped

def role_required(role):
    def decorator(fn):
        @wraps(fn)
        def wrapped(*args, **kwargs):
            if not session.get("user_id"):
                return redirect(url_for("login"))
            if session.get("role") != role:
                flash("You are not authorized to access that page.", "danger")
                return redirect(url_for("dashboard"))
            return fn(*args, **kwargs)
        return wrapped
    return decorator

def parse_route(source, route, destination):
    # User enters intermediate stops separated by commas. Source/destination are included.
    middle = [x.strip().lower() for x in (route or "").split(",") if x.strip()]
    points = [source.strip().lower()] + middle + [destination.strip().lower()]
    result = []
    for p in points:
        if not result or result[-1] != p:
            result.append(p)
    return result

def route_match(driver_points, pickup, dropoff):
    """Return shared route segment length in stop-to-stop edges and route order compatibility."""
    p, d = pickup.strip().lower(), dropoff.strip().lower()
    if p not in driver_points or d not in driver_points:
        return 0, False
    i, j = driver_points.index(p), driver_points.index(d)
    return max(0, j-i), j > i

def estimate_match(ride, pickup, dropoff, requested_time, seats, max_time_gap=45, max_detour=None):
    points = parse_route(ride["source"], ride["route"], ride["destination"])
    shared_edges, ordered = route_match(points, pickup, dropoff)
    if not ordered or shared_edges < 1 or not (1 <= int(seats) <= 8):
        return None
    try:
        driver_time = datetime.fromisoformat(ride["departure"])
        passenger_time = datetime.fromisoformat(requested_time)
        time_gap = abs((driver_time - passenger_time).total_seconds()) / 60
    except Exception:
        return None
    allowed_time = min(float(ride["departure_flex_min"] if ride["departure_flex_min"] is not None else 45), float(max_time_gap))
    if max_time_gap < 0 or max_time_gap > 180 or (max_detour is not None and not 0 <= float(max_detour) <= 30) or time_gap > allowed_time or ride["available_seats"] < seats:
        return None

    # Route distance is an estimate based on the posted trip distance and number of route segments.
    # For a real deployment, replace this estimate with a routing provider's road-distance API.
    segment_count = max(1, len(points)-1)
    avg_segment = float(ride["distance_km"]) / segment_count
    shared_km = min(float(ride["distance_km"]), shared_edges * avg_segment)
    # Detour estimate: 2 km per off-route pickup/dropoff plus a small timing penalty.
    detour_km = max(0.0, (2.0 if pickup.lower() not in points else 0.0) +
                    (2.0 if dropoff.lower() not in points else 0.0))
    # Since valid pickup/dropoff must be on route, detour is zero for exact listed waypoints.
    # Add an adjustable conservative 0.5 km for each non-endpoint stop.
    if pickup.lower() not in (points[0], points[-1]): detour_km += 0.5
    if dropoff.lower() not in (points[0], points[-1]): detour_km += 0.5
    detour_pct = (detour_km / max(float(ride["distance_km"]), 1)) * 100
    driver_detour_limit = float(ride["max_detour_km"] if ride["max_detour_km"] is not None else 5.0)
    requested_detour_limit = float(max_detour) if max_detour is not None else driver_detour_limit
    effective_detour_limit = min(driver_detour_limit, requested_detour_limit)
    if detour_km > effective_detour_limit or detour_pct > 20:
        return None
    total_trip_cost = float(ride["distance_km"]) * float(ride["cost_per_km"])
    # Cost is divided across driver + passengers after booking, per passenger share.
    fare = round((total_trip_cost / (1 + seats)) * seats, 2)
    score = round((shared_km * 2) - (detour_km * 3) - (time_gap / 15) + min(ride["available_seats"], 5), 2)
    return {"shared_km": round(shared_km,2), "detour_km": round(detour_km,2),
            "time_gap": round(time_gap,1), "fare": fare, "score": score,
            "detour_limit": round(effective_detour_limit,1),
            "departure_delta": "Earlier" if datetime.fromisoformat(ride["departure"]) < datetime.fromisoformat(requested_time) else ("Later" if datetime.fromisoformat(ride["departure"]) > datetime.fromisoformat(requested_time) else "Exact")}

@app.route("/")
def index():
    if session.get("user_id"):
        return redirect(url_for("dashboard"))
    return render_template("index.html")

@app.route("/register", methods=["GET","POST"])
def register():
    if request.method == "POST":
        name = request.form.get("name","").strip()
        email = request.form.get("email","").strip().lower()
        phone = request.form.get("phone","").strip()
        password = request.form.get("password","")
        if not name or not email or "@" not in email or len(password) < 8:
            flash("Enter your name, a valid email address and a password with at least 8 characters.", "danger")
            return render_template("register.html")
        try:
            db = get_db()
            db.execute("""INSERT INTO users(name,email,phone,password_hash,role,status,created_at)
                          VALUES(?,?,?,?, 'user','active',?)""",
                       (name,email,phone,generate_password_hash(password),datetime.now().isoformat(timespec="seconds")))
            db.commit()
            flash("Registration successful. Please log in.", "success")
            return redirect(url_for("login"))
        except sqlite3.IntegrityError:
            get_db().rollback()
            flash("An account with this email already exists. Please log in instead.", "warning")
    return render_template("register.html")

@app.route("/login", methods=["GET","POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email","").strip().lower()
        password = request.form.get("password","")
        user = get_db().execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        if not user or not check_password_hash(user["password_hash"], password):
            flash("Invalid email or password. Check your details and try again.", "danger")
        elif user["status"] != "active":
            flash("Your account is deactivated. Contact the administrator.", "danger")
        else:
            session.clear()
            session["user_id"] = user["id"]
            session["name"] = user["name"]
            session["role"] = user["role"]
            session.permanent = True
            flash(f"Welcome back, {user['name']}!", "success")
            return redirect(url_for("admin_dashboard" if user["role"]=="admin" else "dashboard"))
    return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("index"))

def driver_analytics(user_id):
    """Driver analytics based on accepted bookings and recorded demo-wallet transactions."""
    db = get_db()
    now = datetime.now()
    week_start = (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    earnings = db.execute("""
        SELECT
          COALESCE(SUM(CASE WHEN status='completed' AND created_at >= ? THEN amount ELSE 0 END),0) AS weekly,
          COALESCE(SUM(CASE WHEN status='completed' AND created_at >= ? THEN amount ELSE 0 END),0) AS monthly,
          COALESCE(SUM(CASE WHEN status='completed' THEN amount ELSE 0 END),0) AS total
        FROM transactions WHERE payee_id=?
    """, (week_start.isoformat(timespec="seconds"), month_start.isoformat(timespec="seconds"), user_id)).fetchone()
    counts = db.execute("""
        SELECT
          SUM(CASE WHEN b.status='pending' THEN 1 ELSE 0 END) AS pending,
          SUM(CASE WHEN b.status IN ('rejected','cancelled') THEN 1 ELSE 0 END) AS rejected,
          SUM(CASE WHEN b.status='completed' THEN 1 ELSE 0 END) AS completed,
          SUM(CASE WHEN b.status='confirmed' THEN 1 ELSE 0 END) AS in_progress
        FROM bookings b JOIN rides r ON r.id=b.ride_id WHERE r.driver_id=?
    """, (user_id,)).fetchone()
    # No trip end-time is stored; estimate hours at 30 km/h for rides with accepted bookings.
    hours = db.execute("""
        SELECT COALESCE(SUM(r.distance_km),0) / 30.0
        FROM rides r WHERE r.driver_id=? AND EXISTS
          (SELECT 1 FROM bookings b WHERE b.ride_id=r.id AND b.status IN ('confirmed','completed'))
    """, (user_id,)).fetchone()[0]
    return {"weekly": float(earnings["weekly"] or 0), "monthly": float(earnings["monthly"] or 0),
            "total": float(earnings["total"] or 0), "pending": int(counts["pending"] or 0),
            "rejected": int(counts["rejected"] or 0), "completed": int(counts["completed"] or 0),
            "in_progress": int(counts["in_progress"] or 0), "hours": round(float(hours or 0), 1)}

@app.route("/dashboard")
@login_required
@role_required("user")
def dashboard():
    db = get_db()
    my_rides = db.execute("SELECT * FROM rides WHERE driver_id=? ORDER BY created_at DESC LIMIT 5",(session["user_id"],)).fetchall()
    my_bookings = db.execute("""SELECT b.*,r.source,r.destination,r.departure,u.name AS driver_name
                                FROM bookings b JOIN rides r ON r.id=b.ride_id
                                JOIN users u ON u.id=r.driver_id
                                WHERE b.passenger_id=? ORDER BY b.booked_at DESC LIMIT 5""",(session["user_id"],)).fetchall()
    stats = {
        "rides": db.execute("SELECT COUNT(*) FROM rides WHERE driver_id=?",(session["user_id"],)).fetchone()[0],
        "bookings": db.execute("SELECT COUNT(*) FROM bookings WHERE passenger_id=?",(session["user_id"],)).fetchone()[0],
        "spent": db.execute("SELECT COALESCE(SUM(fare),0) FROM bookings WHERE passenger_id=? AND status='confirmed'",(session["user_id"],)).fetchone()[0]
    }
    driver_stats = driver_analytics(session["user_id"])
    payment_history = db.execute("""
        SELECT strftime('%Y-%W',created_at) AS period, SUM(amount) AS amount
        FROM transactions WHERE payee_id=? AND status='completed'
        GROUP BY period ORDER BY period DESC LIMIT 8
    """, (session["user_id"],)).fetchall()
    monthly_payment_history = db.execute("""
        SELECT strftime('%Y-%m',created_at) AS period, SUM(amount) AS amount
        FROM transactions WHERE payee_id=? AND status='completed'
        GROUP BY period ORDER BY period DESC LIMIT 8
    """, (session["user_id"],)).fetchall()
    trip_insights = db.execute("""
        SELECT r.id,r.source,r.destination,r.departure,r.distance_km,r.available_seats,
               COUNT(b.id) AS rider_trips,
               COALESCE(SUM(CASE WHEN b.status IN ('confirmed','completed') THEN b.seats ELSE 0 END),0) AS accepted_seats,
               COALESCE(AVG(CASE WHEN b.status IN ('confirmed','completed') THEN b.detour_km END),0) AS avg_detour,
               COALESCE(AVG(CASE WHEN b.status IN ('confirmed','completed') THEN b.time_gap_min END),0) AS avg_time_gap
        FROM rides r LEFT JOIN bookings b ON b.ride_id=r.id
        WHERE r.driver_id=? GROUP BY r.id ORDER BY r.departure DESC LIMIT 10
    """, (session["user_id"],)).fetchall()
    passenger_trip_stats = db.execute("""
        SELECT COUNT(*) AS requests, COUNT(DISTINCT ride_id) AS unique_rides,
               COALESCE(SUM(CASE WHEN status IN ('confirmed','completed') THEN seats ELSE 0 END),0) AS accepted_seats,
               COALESCE(AVG(detour_km),0) AS avg_detour,
               COALESCE(AVG(time_gap_min),0) AS avg_time_gap
        FROM bookings WHERE passenger_id=?
    """, (session["user_id"],)).fetchone()
    return render_template("dashboard.html", my_rides=my_rides, my_bookings=my_bookings,
                           stats=stats, driver_stats=driver_stats,
                           payment_history=list(reversed(payment_history)),
                           monthly_payment_history=list(reversed(monthly_payment_history)),
                           trip_insights=trip_insights, passenger_trip_stats=passenger_trip_stats)

@app.route("/rides/new", methods=["GET","POST"])
@login_required
@role_required("user")
def create_ride():
    if request.method == "POST":
        f=request.form
        try:
            seats=int(f.get("seats",0)); distance=float(f.get("distance_km",0)); cost=float(f.get("cost_per_km",0))
            max_detour=float(f.get("max_detour_km",5)); departure_flex=int(f.get("departure_flex_min",45))
            departure=datetime.fromisoformat(f.get("departure",""))
            if seats < 1 or seats > 8 or distance <= 0 or cost <= 0 or not 0 <= max_detour <= 30 or not 0 <= departure_flex <= 180: raise ValueError()
            if departure < datetime.now()-timedelta(minutes=1): raise ValueError()
            get_db().execute("""INSERT INTO rides(driver_id,source,destination,route,departure,total_seats,available_seats,distance_km,cost_per_km,notes,max_detour_km,departure_flex_min,created_at)
                                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (session["user_id"],f["source"].strip(),f["destination"].strip(),f.get("route","").strip(),
                 departure.isoformat(timespec="minutes"),seats,seats,distance,cost,f.get("notes","").strip(),
                 max_detour,departure_flex,datetime.now().isoformat(timespec="seconds")))
            get_db().commit()
            flash("Your ride has been published.", "success")
            return redirect(url_for("dashboard"))
        except Exception:
            flash("Please check the ride details. Departure must be in the future and numeric values must be positive.", "danger")
    return render_template("create_ride.html")

@app.route("/my-rides")
@login_required
@role_required("user")
def my_rides():
    rows = get_db().execute("""SELECT r.*,
        (SELECT COUNT(*) FROM bookings b WHERE b.ride_id=r.id AND b.status='pending') AS pending_requests,
        (SELECT COUNT(*) FROM bookings b WHERE b.ride_id=r.id AND b.status IN ('confirmed','completed')) AS accepted_requests
        FROM rides r WHERE r.driver_id=? ORDER BY r.created_at DESC""", (session["user_id"],)).fetchall()
    return render_template("my_rides.html", rides=rows)

@app.route("/rides/<int:ride_id>/edit", methods=["GET", "POST"])
@login_required
@role_required("user")
def edit_ride(ride_id):
    db = get_db()
    ride = db.execute("SELECT * FROM rides WHERE id=? AND driver_id=? AND status='active'",
                      (ride_id, session["user_id"])).fetchone()
    if not ride:
        flash("Ride not found or you do not have permission to modify it.", "danger")
        return redirect(url_for("dashboard"))
    locked = db.execute("SELECT COUNT(*) FROM bookings WHERE ride_id=? AND status IN ('confirmed','completed')",
                        (ride_id,)).fetchone()[0]
    if locked:
        flash("This ride cannot be modified because at least one passenger has an accepted booking.", "warning")
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        f = request.form
        try:
            seats = int(f.get("seats", 0)); distance = float(f.get("distance_km", 0))
            cost = float(f.get("cost_per_km", 0)); max_detour = float(f.get("max_detour_km", 5))
            departure_flex = int(f.get("departure_flex_min", 45))
            departure = datetime.fromisoformat(f.get("departure", ""))
            if not f.get("source", "").strip() or not f.get("destination", "").strip(): raise ValueError()
            if seats < 1 or seats > 8 or distance <= 0 or cost <= 0 or not 0 <= max_detour <= 30 or not 0 <= departure_flex <= 180: raise ValueError()
            if departure < datetime.now() - timedelta(minutes=1): raise ValueError()
            used = db.execute("SELECT COALESCE(SUM(seats),0) FROM bookings WHERE ride_id=? AND status='confirmed'", (ride_id,)).fetchone()[0]
            if seats < used: raise ValueError()
            db.execute("""UPDATE rides SET source=?,destination=?,route=?,departure=?,total_seats=?,
                          available_seats=?,distance_km=?,cost_per_km=?,notes=?,max_detour_km=?,departure_flex_min=?
                          WHERE id=? AND driver_id=?""",
                       (f["source"].strip(), f["destination"].strip(), f.get("route", "").strip(),
                        departure.isoformat(timespec="minutes"), seats, seats-used, distance, cost,
                        f.get("notes", "").strip(), max_detour, departure_flex, ride_id, session["user_id"]))
            # Existing unaccepted requests were made against the old trip details.
            db.execute("UPDATE bookings SET status='cancelled',responded_at=? WHERE ride_id=? AND status='pending'",
                       (datetime.now().isoformat(timespec="seconds"), ride_id))
            db.commit()
            flash("Ride details updated. Pending requests for the previous details were cancelled.", "success")
            return redirect(url_for("dashboard"))
        except (ValueError, TypeError, KeyError):
            db.rollback()
            flash("Please enter valid ride details. Departure must be in the future and numeric values must be positive.", "danger")
    return render_template("create_ride.html", ride=ride, editing=True)

@app.route("/rides/<int:ride_id>/delete", methods=["POST"])
@login_required
@role_required("user")
def delete_ride(ride_id):
    db = get_db()
    try:
        db.execute("BEGIN IMMEDIATE")
        ride = db.execute("SELECT * FROM rides WHERE id=? AND driver_id=? AND status='active'",
                          (ride_id, session["user_id"])).fetchone()
        if not ride:
            db.rollback(); flash("Ride not found or already removed.", "danger")
            return redirect(url_for("dashboard"))
        accepted = db.execute("SELECT COUNT(*) FROM bookings WHERE ride_id=? AND status IN ('confirmed','completed')",
                              (ride_id,)).fetchone()[0]
        if accepted:
            db.rollback(); flash("This ride cannot be deleted because it has accepted or completed bookings.", "warning")
            return redirect(url_for("dashboard"))
        now = datetime.now().isoformat(timespec="seconds")
        db.execute("UPDATE bookings SET status='cancelled',responded_at=? WHERE ride_id=? AND status='pending'", (now, ride_id))
        db.execute("UPDATE rides SET status='cancelled' WHERE id=?", (ride_id,))
        db.commit(); flash("Ride removed. Any pending booking requests were cancelled.", "success")
    except Exception:
        db.rollback(); flash("Could not remove this ride. Please try again.", "danger")
    return redirect(url_for("dashboard"))

@app.route("/rides/search", methods=["GET","POST"])
@login_required
@role_required("user")
def search_rides():
    matches=[]
    if request.method=="POST":
        f=request.form
        pickup=f.get("pickup","").strip(); dropoff=f.get("dropoff","").strip()
        requested_time=f.get("departure","")
        try:
            seats=int(f.get("seats",1)); max_time_gap=int(f.get("max_time_gap",45)); max_detour=float(f.get("max_detour_km",5))
        except (TypeError, ValueError):
            seats,max_time_gap,max_detour=1,45,5.0
        if pickup and dropoff and requested_time and seats > 0 and 0 <= max_time_gap <= 180 and 0 <= max_detour <= 30:
            rows=get_db().execute("""SELECT r.*,u.name AS driver_name,u.phone AS driver_phone
                                     FROM rides r JOIN users u ON u.id=r.driver_id
                                     WHERE r.status='active' AND r.driver_id != ? AND r.available_seats >= ?
                                     ORDER BY r.departure""",(session["user_id"],seats)).fetchall()
            for ride in rows:
                result=estimate_match(ride,pickup,dropoff,requested_time,seats,max_time_gap,max_detour)
                if result:
                    matches.append({"ride":ride,"match":result})
            matches.sort(key=lambda x:x["match"]["score"],reverse=True)
        else:
            flash("Complete all search fields.", "warning")
    return render_template("search_rides.html",matches=matches)

@app.route("/book/<int:ride_id>", methods=["POST"])
@login_required
@role_required("user")
def book_ride(ride_id):
    db=get_db()
    ride=db.execute("SELECT * FROM rides WHERE id=? AND status='active'",(ride_id,)).fetchone()
    if not ride or ride["driver_id"]==session["user_id"]:
        flash("This ride is not available for booking.", "danger")
        return redirect(url_for("search_rides"))
    pickup=request.form.get("pickup","").strip(); dropoff=request.form.get("dropoff","").strip()
    requested_time=request.form.get("departure","")
    try:
        seats=int(request.form.get("seats",1))
        max_time_gap=int(request.form.get("max_time_gap",45))
        max_detour=float(request.form.get("max_detour_km",5))
    except (TypeError, ValueError):
        seats,max_time_gap,max_detour=1,45,5.0
    result=estimate_match(ride,pickup,dropoff,requested_time,seats,max_time_gap,max_detour) if pickup and dropoff and requested_time else None
    if not result:
        flash("The ride no longer satisfies route, time or seat conditions. Search again.", "danger")
        return redirect(url_for("search_rides"))
    try:
        db.execute("BEGIN IMMEDIATE")
        fresh=db.execute("SELECT * FROM rides WHERE id=? AND status='active'",(ride_id,)).fetchone()
        if not fresh or fresh["available_seats"] < seats:
            db.rollback(); flash("Not enough seats remain.", "danger"); return redirect(url_for("search_rides"))
        total_cost=float(fresh["distance_km"])*float(fresh["cost_per_km"])
        fare=round((total_cost/(1+seats))*seats,2)
        cur=db.execute("""INSERT INTO bookings(ride_id,passenger_id,pickup,dropoff,seats,detour_km,shared_km,time_gap_min,passenger_departure,fare,status,booked_at)
                          VALUES(?,?,?,?,?,?,?,?,?,?, 'pending',?)""",
                       (ride_id,session["user_id"],pickup,dropoff,seats,result["detour_km"],result["shared_km"],result["time_gap"],requested_time,fare,datetime.now().isoformat(timespec="seconds")))
        booking_id=cur.lastrowid
        # The driver must approve before seats are reserved and a demo payment is recorded.
        db.commit()
        passenger = db.execute("SELECT name,email FROM users WHERE id=?", (session["user_id"],)).fetchone()
        sent, reason = notify_booking_request(passenger["email"], passenger["name"], booking_id,
                                               fresh, pickup, dropoff, fresh["departure"], seats)
        flash("Booking request sent to the driver. Your ride will be confirmed only after the driver accepts.", "info")
        if sent:
            flash(f"Booking request email sent to {passenger['email']}.", "success")
        else:
            app.logger.warning("Booking request email not sent for #%s: %s", booking_id, reason)
            flash("Your booking is saved, but the email alert could not be delivered. Check SMTP settings.", "warning")
    except Exception:
        db.rollback()
        flash("Booking could not be completed. Please try again.", "danger")
    return redirect(url_for("my_bookings"))

@app.route("/bookings")
@login_required
@role_required("user")
def my_bookings():
    db=get_db()
    rows=db.execute("""SELECT b.*,r.source,r.destination,r.departure,u.name AS driver_name,
                             t.transaction_ref,t.payment_method,t.status AS payment_status
                             FROM bookings b JOIN rides r ON r.id=b.ride_id
                             JOIN users u ON u.id=r.driver_id
                             LEFT JOIN transactions t ON t.booking_id=b.id
                             WHERE b.passenger_id=? ORDER BY b.booked_at DESC""",(session["user_id"],)).fetchall()
    driver_requests=db.execute("""SELECT b.*,r.source,r.destination,r.departure,r.driver_id,
                                  p.name AS passenger_name,p.email AS passenger_email,p.phone AS passenger_phone
                                  FROM bookings b JOIN rides r ON r.id=b.ride_id
                                  JOIN users p ON p.id=b.passenger_id
                                  WHERE r.driver_id=? ORDER BY CASE b.status WHEN 'pending' THEN 0 ELSE 1 END,b.booked_at DESC""",(session["user_id"],)).fetchall()
    return render_template("bookings.html",bookings=rows,driver_requests=driver_requests)

@app.route("/booking/<int:booking_id>/<action>", methods=["POST"])
@login_required
@role_required("user")
def respond_booking(booking_id, action):
    if action not in ("accept", "reject", "complete"):
        flash("Invalid booking response.", "danger")
        return redirect(url_for("my_bookings"))
    db=get_db()
    try:
        db.execute("BEGIN IMMEDIATE")
        booking=db.execute("""SELECT b.*,r.driver_id,r.available_seats,r.distance_km,r.cost_per_km,
                                      r.source,r.destination,r.departure,p.name AS passenger_name,p.email AS passenger_email
                                FROM bookings b JOIN rides r ON r.id=b.ride_id
                                JOIN users p ON p.id=b.passenger_id WHERE b.id=?""",(booking_id,)).fetchone()
        if not booking or booking["driver_id"] != session["user_id"]:
            db.rollback(); flash("Booking request not found for your rides.","danger")
            return redirect(url_for("my_bookings"))
        if action == "complete":
            if booking["status"] != "confirmed":
                db.rollback(); flash("Only an accepted booking can be marked completed.","warning")
                return redirect(url_for("my_bookings"))
        elif booking["status"] != "pending":
            db.rollback(); flash("This booking request has already been processed.","warning")
            return redirect(url_for("my_bookings"))
        now=datetime.now().isoformat(timespec="seconds")
        if action == "reject":
            db.execute("UPDATE bookings SET status='rejected',responded_at=? WHERE id=?",(now,booking_id))
            db.commit(); flash("Booking request rejected. The passenger's request is cancelled.","info")
        elif action == "complete":
            if booking["status"] != "confirmed":
                db.rollback(); flash("Only an accepted booking can be marked completed.","warning")
            else:
                db.execute("UPDATE bookings SET status='completed',responded_at=? WHERE id=?",(now,booking_id))
                db.commit(); flash("Ride marked as completed.","success")
        else:
            if booking["available_seats"] < booking["seats"]:
                db.execute("UPDATE bookings SET status='cancelled',responded_at=? WHERE id=?",(now,booking_id))
                db.commit(); flash("Not enough seats remain. The request has been cancelled.","danger")
            else:
                db.execute("UPDATE rides SET available_seats=available_seats-? WHERE id=?",(booking["seats"],booking["ride_id"]))
                db.execute("UPDATE bookings SET status='confirmed',responded_at=? WHERE id=?",(now,booking_id))
                ref="CP"+datetime.now().strftime("%Y%m%d%H%M%S")+str(booking_id)
                db.execute("""INSERT INTO transactions(booking_id,payer_id,payee_id,amount,payment_method,status,transaction_ref,created_at)
                              VALUES(?,?,?,?,?,'completed',?,?)""",
                           (booking_id,booking["passenger_id"],session["user_id"],booking["fare"],"Demo wallet",ref,now))
                db.commit()
                sent, reason = notify_booking_accepted(
                    booking["passenger_email"], booking["passenger_name"], booking_id,
                    booking, booking["passenger_departure"] or booking["departure"])
                flash("Booking accepted. The passenger is now confirmed and the demo transaction has been recorded.","success")
                if sent:
                    flash(f"Confirmation email sent to {booking['passenger_email']}.", "success")
                else:
                    app.logger.warning("Acceptance email not sent for #%s: %s", booking_id, reason)
                    flash("Booking accepted, but the email alert could not be delivered. Check SMTP settings.", "warning")
    except Exception:
        db.rollback(); flash("Could not process this booking. Please try again.","danger")
    return redirect(url_for("my_bookings"))

@app.route("/booking/<int:booking_id>/cancel", methods=["POST"])
@login_required
@role_required("user")
def cancel_booking(booking_id):
    db = get_db()
    cur = db.execute("UPDATE bookings SET status='cancelled',responded_at=? WHERE id=? AND passenger_id=? AND status='pending'",
                     (datetime.now().isoformat(timespec="seconds"), booking_id, session["user_id"]))
    db.commit()
    if cur.rowcount:
        flash("Your booking request has been cancelled. The driver has not accepted it, so no seats or payment were committed.", "success")
    else:
        flash("Only your pending, not-yet-accepted booking requests can be cancelled here.", "warning")
    return redirect(url_for("my_bookings"))

@app.route("/api/ride-points")
@login_required
@role_required("user")
def ride_points():
    rows=get_db().execute("SELECT source,destination,route FROM rides WHERE status='active'").fetchall()
    points={}
    for row in rows:
        raw=[row["source"]]+[x.strip() for x in (row["route"] or "").split(",") if x.strip()]+[row["destination"]]
        for point in raw:
            clean=point.strip()
            if clean:
                points.setdefault(clean.casefold(), clean)
    return jsonify(sorted(points.values(), key=str.casefold))

@app.route("/admin")
@login_required
@role_required("admin")
def admin_dashboard():
    db=get_db()
    users=db.execute("SELECT * FROM users WHERE role='user' ORDER BY created_at DESC").fetchall()
    transactions=db.execute("""SELECT t.*,p.name AS payer_name,d.name AS payee_name,b.ride_id
                              FROM transactions t JOIN users p ON p.id=t.payer_id
                              JOIN users d ON d.id=t.payee_id JOIN bookings b ON b.id=t.booking_id
                              ORDER BY t.created_at DESC LIMIT 100""").fetchall()
    driver_rows = db.execute("""
        SELECT u.id, u.name, u.email,
          COUNT(DISTINCT r.id) AS rides_offered,
          SUM(CASE WHEN b.status='pending' THEN 1 ELSE 0 END) AS pending,
          SUM(CASE WHEN b.status IN ('rejected','cancelled') THEN 1 ELSE 0 END) AS rejected,
          SUM(CASE WHEN b.status='completed' THEN 1 ELSE 0 END) AS completed,
          SUM(CASE WHEN b.status='confirmed' THEN 1 ELSE 0 END) AS in_progress,
          COALESCE((SELECT SUM(t.amount) FROM transactions t
                    WHERE t.payee_id=u.id AND t.status='completed'),0) AS earnings
        FROM users u
        LEFT JOIN rides r ON r.driver_id=u.id
        LEFT JOIN bookings b ON b.ride_id=r.id
        WHERE u.role='user' AND EXISTS (SELECT 1 FROM rides rx WHERE rx.driver_id=u.id)
        GROUP BY u.id ORDER BY u.name COLLATE NOCASE
    """).fetchall()
    driver_analytics_rows = [dict(row) for row in driver_rows]
    stats={
        "users":db.execute("SELECT COUNT(*) FROM users WHERE role='user'").fetchone()[0],
        "active":db.execute("SELECT COUNT(*) FROM users WHERE role='user' AND status='active'").fetchone()[0],
        "rides":db.execute("SELECT COUNT(*) FROM rides").fetchone()[0],
        "transactions":db.execute("SELECT COUNT(*) FROM transactions").fetchone()[0],
        "revenue":db.execute("SELECT COALESCE(SUM(amount),0) FROM transactions WHERE status='completed'").fetchone()[0]
    }
    return render_template("admin.html",users=users,transactions=transactions,stats=stats,driver_analytics=driver_analytics_rows)

@app.route("/admin/user/<int:user_id>/<action>",methods=["POST"])
@login_required
@role_required("admin")
def admin_user_action(user_id,action):
    db=get_db()
    user=db.execute("SELECT * FROM users WHERE id=? AND role='user'",(user_id,)).fetchone()
    if not user:
        flash("User not found.", "danger")
    elif action=="activate":
        db.execute("UPDATE users SET status='active' WHERE id=?",(user_id,)); db.commit(); flash("User activated.","success")
    elif action=="deactivate":
        db.execute("UPDATE users SET status='inactive' WHERE id=?",(user_id,)); db.commit(); flash("User deactivated.","success")
    elif action=="delete":
        # Preserve financial/audit history by anonymizing the account rather than deleting linked records.
        db.execute("UPDATE users SET name='Deleted User',email=?,phone='',status='inactive' WHERE id=?",
                   (f"deleted_{user_id}@invalid.local",user_id))
        db.commit(); flash("User account anonymized and deactivated; transaction history retained.","success")
    else:
        flash("Invalid action.","danger")
    return redirect(url_for("admin_dashboard"))

@app.errorhandler(404)
def not_found(e):
    return render_template("error.html", message="The requested page was not found."),404

if __name__ == "__main__":
    init_db()
    app.run(debug=True)
