from flask import Flask, request, redirect, url_for, Response
import json
import os
from datetime import datetime, timedelta
import requests

app = Flask(__name__)

# --------------------------
# TEACHERS + LOCATIONS
# --------------------------
TEACHERS = [
    "Mr. Sanjeev Kumar Bhardwaj",
    "Ms Mandira Ghaywat",
    "Ms Shalini Verma",
    "Ms Anjali Deshpande",
    "Ms Sonali Narekar",
    "Ms Divya Tripathi",
    "Ms. Akshata Chopada",
    "Ms. Swati Pande",
    "Ms. Ipsita Bose",
    "Ms Pooja Lalkarn",
    "Mr Shubham Kamble",
    "Dr Bhagwat Dhole",
    "Ms Jaya Singh",
    "Ms. Kanta Rajguru",
    "Ms. Gayatri Saptarshi",
    "Ms Priyanka Gaikwad",
    "Ms. Monica Lokhande",
    "Ms. Payal Borage",
    "Ms. Shital Suryawanshi",
    "Mr. Devendra Raut",
    "Ms Shikha Saxena",
    "Ms Smita Kamble",
    "Ms Dhanashree Sarwan"
]

LOCATION_NAMES = [
    "Science lab", "reserved parking", "class 1", "class 2", "class 3", "staff room", "MI room", "canteen",
    "Children with special need male", "Children with special need female", "boys washroom", "Left staircase",
    "left lift", "Reception and waiting area", "AO cabin", "Admin room", "Conference Room", "Principal Cabin",
    "Account Room", "right lift", "right staircase", "girls washroom", "Podar Prep washroom", "computer lab",
    "Podar PJK Headmistress room", "Nursery classroom", "Junior KG classroom", "Senior KG classroom", "Library",
    "Podar prep play area", "GM office", "Yoga room", "Hub office", "chess room", "dance room", "Table tennis room",
    "empty room floor 1", "Boys washroom top", "Children with special need washroom boys top",
    "Children with special need washroom girls top", "sports room", "music room", "girls washroom top",
    "staff washroom", "maths lab", "server room", "councellor room", "class 4", "class 5", "class 6", "class 7",
    "art and craft room",
]

def make_code(name: str) -> str:
    code = name.strip().lower()
    code = code.replace("&", "and")
    code = "".join(ch if ch.isalnum() or ch.isspace() else "" for ch in code)
    code = "_".join(code.split())
    return code

LOCATIONS = {make_code(n): n for n in LOCATION_NAMES}

# --------------------------
# TELEGRAM CONFIG (2 BOTS)
# --------------------------
ADMIN_BOT_TOKEN = os.getenv("ADMIN_BOT_TOKEN", "").strip()
PRINCIPAL_BOT_TOKEN = os.getenv("PRINCIPAL_BOT_TOKEN", "").strip()

AO_CHAT_ID = os.getenv("AO_CHAT_ID", "").strip()
PRINCIPAL_CHAT_ID = os.getenv("PRINCIPAL_CHAT_ID", "").strip()

ESCALATION_MINUTES = int(os.getenv("ESCALATION_MINUTES", "15"))

# Optional security for Telegram webhook (matches Telegram's secret_token header)
ADMIN_WEBHOOK_SECRET = os.getenv("ADMIN_WEBHOOK_SECRET", "").strip()

# Your Render URL (optional, but useful for QR generation later)
PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "").strip()

# ✅ Dashboard protection PIN: Admin/Principal require ?key=PIN
# Set in Render ENV. Example: DASHBOARD_KEY=4829
DASHBOARD_KEY = os.getenv("DASHBOARD_KEY", "").strip()

# --------------------------
# DATA STORAGE (JSON)
# --------------------------
DATA_FILE = "data/issues.json"

def ensure_data_file():
    os.makedirs("data", exist_ok=True)
    if not os.path.exists(DATA_FILE):
        with open(DATA_FILE, "w") as f:
            json.dump([], f)

def load_issues():
    ensure_data_file()
    with open(DATA_FILE, "r") as f:
        return json.load(f)

def save_issues(issues):
    ensure_data_file()
    with open(DATA_FILE, "w") as f:
        json.dump(issues, f, indent=2)

def now_str():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

def parse_dt(s: str):
    if not s:
        return None
    return datetime.strptime(s, "%Y-%m-%d %H:%M:%S")

def minutes_between(a: str, b: str):
    da = parse_dt(a)
    db = parse_dt(b)
    if not da or not db:
        return None
    return int((db - da).total_seconds() // 60)

# --------------------------
# DASHBOARD ACCESS GUARD
# --------------------------
def require_dashboard_key():
    """
    If DASHBOARD_KEY is set, admin/principal pages require ?key=... to match.
    If DASHBOARD_KEY is empty, we allow access (not recommended for production).
    """
    if not DASHBOARD_KEY:
        return None

    key = request.args.get("key", "").strip()
    if key != DASHBOARD_KEY:
        return page(
            "Access denied",
            """
            <div class="row justify-content-center">
              <div class="col-lg-7">
                <div class="card shadow-soft p-4">
                  <h3 class="mb-2">⛔ Access denied</h3>
                  <div class="text-secondary">This page is for school management only.</div>
                </div>
              </div>
            </div>
            """,
            nav=False
        ), 403
    return None

def key_qs():
    """Convenience: keep key in admin/principal links."""
    return request.args.get("key", "").strip()

# --------------------------
# TELEGRAM HELPERS
# --------------------------
def tg_api(bot_token: str, method: str, payload: dict):
    if not bot_token:
        return None
    try:
        url = f"https://api.telegram.org/bot{bot_token}/{method}"
        return requests.post(url, json=payload, timeout=10).json()
    except Exception:
        return None

def admin_issue_text(issue: dict) -> str:
    lines = [
        f"🧾 ISSUE #{issue['id']}",
        f"📍 Location: {issue['location_name']}",
        f"👤 By: {issue['teacher_name']}",
        f"📝 {issue['issue_text']}",
        f"⏱ Created: {issue['created_at']}",
        f"📌 Status: {issue['status']}",
    ]
    if issue.get("assigned_at"):
        lines.append(f"✅ Assigned: {issue['assigned_at']}")
    if issue.get("resolved_at"):
        lines.append(f"🟢 Resolved: {issue['resolved_at']}")
    return "\n".join(lines)

def admin_keyboard_for(issue: dict):
    if issue["status"] == "NEW":
        return {"inline_keyboard": [[
            {"text": "Assign ✅", "callback_data": f"A:{issue['id']}"},
            {"text": "Resolve 🟢", "callback_data": f"R:{issue['id']}"}
        ]]}
    if issue["status"] == "ASSIGNED":
        return {"inline_keyboard": [[
            {"text": "Resolve 🟢", "callback_data": f"R:{issue['id']}"}
        ]]}
    return {"inline_keyboard": []}

def tg_send_admin_issue(issue: dict):
    if not (ADMIN_BOT_TOKEN and AO_CHAT_ID):
        return
    payload = {
        "chat_id": AO_CHAT_ID,
        "text": admin_issue_text(issue),
        "reply_markup": admin_keyboard_for(issue),
    }
    tg_api(ADMIN_BOT_TOKEN, "sendMessage", payload)

def tg_send_principal(text: str):
    if not (PRINCIPAL_BOT_TOKEN and PRINCIPAL_CHAT_ID):
        return
    tg_api(PRINCIPAL_BOT_TOKEN, "sendMessage", {"chat_id": PRINCIPAL_CHAT_ID, "text": text})

# --------------------------
# UI HELPERS
# --------------------------
def page(title, body, nav=True):
    nav_html = ""
    if nav:
        nav_html = """
  <nav class="navbar navbar-expand-lg bg-white border-bottom">
    <div class="container">
      <a class="navbar-brand fw-semibold" href="/">🏫 SchoolOps</a>
      <div class="d-flex gap-2">
        <a class="btn btn-outline-primary btn-sm" href="/admin">Admin</a>
        <a class="btn btn-outline-dark btn-sm" href="/principal">Principal</a>
        <a class="btn btn-outline-secondary btn-sm" href="/locations">Locations</a>
      </div>
    </div>
  </nav>
"""

    return f"""
<!doctype html>
<html>
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{title}</title>
  <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.3/dist/css/bootstrap.min.css" rel="stylesheet">
  <script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js"></script>
  <style>
    body {{ background: #f6f7fb; }}
    .card {{ border: 0; border-radius: 16px; }}
    .shadow-soft {{ box-shadow: 0 10px 30px rgba(16,24,40,0.08); }}
    .badge-status {{ font-size: 0.85rem; }}
    .mono {{ font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, "Liberation Mono", "Courier New", monospace; }}
  </style>
</head>
<body>
  {nav_html}
  <main class="container my-4">
    {body}
  </main>
</body>
</html>
"""

def status_badge(status):
    if status == "NEW":
        cls = "bg-warning text-dark"
    elif status == "ASSIGNED":
        cls = "bg-info text-dark"
    else:
        cls = "bg-success"
    return f'<span class="badge {cls} badge-status">{status}</span>'

# --------------------------
# ROUTES (WEB)
# --------------------------
@app.get("/")
def home():
    # Home is management-facing (nav ON)
    sample_links = list(LOCATIONS.items())[:10]
    links = "".join([
        f'<li class="list-group-item d-flex justify-content-between align-items-center">'
        f'{name}<a class="btn btn-sm btn-outline-primary" href="/l/{code}">Open</a></li>'
        for code, name in sample_links
    ])

    body = f"""
<div class="row g-3">
  <div class="col-lg-7">
    <div class="card shadow-soft p-4">
      <h2 class="mb-2">SchoolOps is running ✅</h2>
      <p class="text-secondary mb-3">
        Teachers report issues via QR. Admin assigns/resolves. Principal gets reports and escalations.
      </p>
      <div class="text-secondary small">
        Teacher pages hide all admin links & navbar.
      </div>
    </div>
  </div>

  <div class="col-lg-5">
    <div class="card shadow-soft p-4">
      <h5 class="mb-3">Quick Test Links</h5>
      <ul class="list-group">{links}</ul>
    </div>
  </div>
</div>
"""
    return page("SchoolOps", body, nav=True)

@app.get("/locations")
def list_locations():
    # Keep this management-facing for now (nav ON)
    rows = ""
    for code, name in sorted(LOCATIONS.items(), key=lambda x: x[1].lower()):
        rows += f"""
<tr>
  <td class="fw-semibold">{name}</td>
  <td class="mono">{code}</td>
  <td><a class="btn btn-sm btn-outline-primary" href="/l/{code}">Open</a></td>
</tr>
"""
    body = f"""
<div class="card shadow-soft p-4">
  <h3 class="mb-1">📍 Locations + Codes</h3>
  <p class="text-secondary mb-3">These codes become the QR links.</p>
  <div class="table-responsive">
    <table class="table table-hover align-middle">
      <thead><tr><th>Location</th><th>Code</th><th></th></tr></thead>
      <tbody>{rows}</tbody>
    </table>
  </div>
</div>
"""
    return page("Locations", body, nav=True)

@app.get("/l/<code>")
def location_page(code):
    location_name = LOCATIONS.get(code)
    if not location_name:
        return page("Invalid", '<div class="alert alert-danger">Invalid location code.</div>', nav=False), 404

    options = "\n".join([f"<option value='{t}'></option>" for t in TEACHERS])

    body = f"""
<div class="row justify-content-center">
  <div class="col-lg-7">
    <div class="card shadow-soft p-4">
      <div class="d-flex justify-content-between align-items-start">
        <div>
          <h3 class="mb-1">📍 {location_name}</h3>
          <div class="text-secondary">Report issue in 10 seconds ✅</div>
        </div>
        <span class="badge bg-light text-dark border">Teacher</span>
      </div>

      <hr class="my-4"/>

      <form method="POST" action="/submit">
        <input type="hidden" name="location_code" value="{code}">
        <input type="hidden" name="location_name" value="{location_name}">

        <label class="form-label fw-semibold">Issue (one line is enough)</label>
        <input class="form-control form-control-lg" name="issue_text" required
               placeholder="e.g., Fan not working / Floor dirty / Tap leaking">

        <div class="mt-3"></div>

        <label class="form-label fw-semibold">Your name (type to search)</label>
        <input class="form-control form-control-lg" name="teacher_name" list="teachers" required
               placeholder="Start typing your name…">
        <datalist id="teachers">
          {options}
        </datalist>

        <div class="d-flex gap-2 mt-4">
          <button class="btn btn-primary btn-lg" type="submit">Submit ✅</button>
        </div>
      </form>

      <div class="text-secondary small mt-3">
        Your report goes to Admin Office instantly.
      </div>
    </div>
  </div>
</div>
"""
    # ✅ Teacher page: nav OFF
    return page(location_name, body, nav=False)

@app.post("/submit")
def submit_issue():
    location_code = request.form.get("location_code", "").strip()
    location_name = request.form.get("location_name", "").strip()
    issue_text = request.form.get("issue_text", "").strip()
    teacher_name = request.form.get("teacher_name", "").strip()

    if not issue_text:
        return page("Error", '<div class="alert alert-danger">Issue text is required.</div>', nav=False), 400
    if teacher_name not in TEACHERS:
        return page("Error", '<div class="alert alert-danger">Please select a valid teacher name.</div>', nav=False), 400

    issues = load_issues()
    new_id = (max([i["id"] for i in issues], default=0) + 1) if issues else 1

    issue = {
        "id": new_id,
        "location_code": location_code,
        "location_name": location_name,
        "issue_text": issue_text,
        "teacher_name": teacher_name,
        "status": "NEW",
        "created_at": now_str(),
        "assigned_at": "",
        "resolved_at": "",
        "escalated": False
    }

    issues.insert(0, issue)
    save_issues(issues)

    tg_send_admin_issue(issue)

    body = f"""
<div class="row justify-content-center">
  <div class="col-lg-7">
    <div class="card shadow-soft p-4 text-center">
      <h3 class="mb-2">✅ Complaint Submitted</h3>
      <div class="text-secondary mb-3">Admin Office has been notified.</div>

      <div class="border rounded-3 p-3 bg-white text-start">
        <div><span class="text-secondary">Location:</span> <b>{location_name}</b></div>
        <div><span class="text-secondary">Issue:</span> <b>{issue_text}</b></div>
        <div><span class="text-secondary">Teacher:</span> <b>{teacher_name}</b></div>
        <div><span class="text-secondary">Ticket:</span> <span class="mono">#{new_id}</span></div>
      </div>

      <div class="d-flex justify-content-center gap-2 mt-4">
        <a class="btn btn-outline-primary" href="/l/{location_code}">Submit another issue</a>
      </div>
    </div>
  </div>
</div>
"""
    # ✅ Teacher success page: nav OFF, no “Go to Admin”
    return page("Submitted", body, nav=False)

# --------------------------
# ADMIN (PROTECTED)
# --------------------------
@app.get("/admin")
def admin_dashboard():
    guard = require_dashboard_key()
    if guard:
        return guard

    issues = load_issues()
    check_escalations(issues)

    rows = ""
    for i in issues:
        actions = ""
        if i["status"] == "NEW":
            actions = f'<a class="btn btn-sm btn-outline-primary" href="/admin/assign/{i["id"]}?key={key_qs()}">Assign</a>'
        elif i["status"] == "ASSIGNED":
            actions = f'<a class="btn btn-sm btn-success" href="/admin/resolve/{i["id"]}?key={key_qs()}">Resolve</a>'

        rows += f"""
<tr>
  <td class="mono">#{i["id"]}</td>
  <td class="text-secondary">{i["created_at"]}</td>
  <td class="fw-semibold">{i["location_name"]}</td>
  <td>{i["issue_text"]}</td>
  <td>{i["teacher_name"]}</td>
  <td>{status_badge(i["status"])}</td>
  <td class="text-secondary">{i["assigned_at"] or "-"}</td>
  <td class="text-secondary">{i["resolved_at"] or "-"}</td>
  <td>{actions}</td>
</tr>
"""

    body = f"""
<div class="card shadow-soft p-4">
  <div class="d-flex justify-content-between align-items-center flex-wrap gap-2">
    <div>
      <h3 class="mb-1">🛠 Admin Dashboard</h3>
      <div class="text-secondary">Assign and resolve issues quickly.</div>
    </div>
    <div class="d-flex gap-2">
      <a class="btn btn-outline-secondary" href="/admin?key={key_qs()}">Refresh</a>
      <a class="btn btn-outline-danger" href="/admin/clear?key={key_qs()}" onclick="return confirm('Clear ALL issues?');">Clear All</a>
    </div>
  </div>

  <hr class="my-4"/>

  <div class="table-responsive">
    <table class="table table-hover align-middle">
      <thead>
        <tr>
          <th>ID</th><th>Created</th><th>Location</th><th>Issue</th><th>Teacher</th>
          <th>Status</th><th>Assigned</th><th>Resolved</th><th>Actions</th>
        </tr>
      </thead>
      <tbody>{rows}</tbody>
    </table>
  </div>

  <div class="text-secondary small mt-2">
    Escalation: if not assigned within {ESCALATION_MINUTES} minutes → principal gets Telegram.
  </div>
</div>
"""
    return page("Admin", body, nav=True)

@app.get("/admin/assign/<int:issue_id>")
def admin_assign(issue_id):
    guard = require_dashboard_key()
    if guard:
        return guard

    issues = load_issues()
    updated = None
    for i in issues:
        if i["id"] == issue_id and i["status"] == "NEW":
            i["status"] = "ASSIGNED"
            i["assigned_at"] = now_str()
            updated = i
            break
    if updated:
        save_issues(issues)
    return redirect(url_for("admin_dashboard", key=key_qs()))

@app.get("/admin/resolve/<int:issue_id>")
def admin_resolve(issue_id):
    guard = require_dashboard_key()
    if guard:
        return guard

    issues = load_issues()
    updated = None
    for i in issues:
        if i["id"] == issue_id and i["status"] in ["NEW", "ASSIGNED"]:
            if not i["assigned_at"]:
                i["assigned_at"] = now_str()
            i["status"] = "RESOLVED"
            i["resolved_at"] = now_str()
            updated = i
            break
    if updated:
        save_issues(issues)
    return redirect(url_for("admin_dashboard", key=key_qs()))

@app.get("/admin/clear")
def admin_clear():
    guard = require_dashboard_key()
    if guard:
        return guard

    save_issues([])
    return redirect(url_for("admin_dashboard", key=key_qs()))

# --------------------------
# PRINCIPAL (PROTECTED)
# --------------------------
def filter_by_days(issues, days):
    cutoff = datetime.now() - timedelta(days=days)
    out = []
    for i in issues:
        dt = parse_dt(i["created_at"])
        if dt and dt >= cutoff:
            out.append(i)
    return out

def compute_stats(issues):
    total = len(issues)
    assigned_times = []
    resolved_times = []
    teacher_counts = {}
    location_counts = {}

    for i in issues:
        teacher_counts[i["teacher_name"]] = teacher_counts.get(i["teacher_name"], 0) + 1
        location_counts[i["location_name"]] = location_counts.get(i["location_name"], 0) + 1

        m_assign = minutes_between(i["created_at"], i.get("assigned_at", ""))
        if m_assign is not None:
            assigned_times.append(m_assign)

        m_resolve = minutes_between(i["created_at"], i.get("resolved_at", ""))
        if m_resolve is not None:
            resolved_times.append(m_resolve)

    avg_assign = round(sum(assigned_times) / len(assigned_times), 1) if assigned_times else 0
    avg_resolve = round(sum(resolved_times) / len(resolved_times), 1) if resolved_times else 0

    top_teachers = sorted(teacher_counts.items(), key=lambda x: x[1], reverse=True)[:10]
    top_locations = sorted(location_counts.items(), key=lambda x: x[1], reverse=True)[:10]

    return {
        "total": total,
        "avg_assign": avg_assign,
        "avg_resolve": avg_resolve,
        "top_teachers": top_teachers,
        "top_locations": top_locations,
    }

@app.get("/principal")
def principal_dashboard():
    guard = require_dashboard_key()
    if guard:
        return guard

    issues = load_issues()
    last_7 = filter_by_days(issues, 7)
    last_30 = filter_by_days(issues, 30)

    s7 = compute_stats(last_7)
    s30 = compute_stats(last_30)

    t_labels = [x[0] for x in s30["top_teachers"]]
    t_values = [x[1] for x in s30["top_teachers"]]
    l_labels = [x[0] for x in s30["top_locations"]]
    l_values = [x[1] for x in s30["top_locations"]]

    body = f"""
<div class="row g-3">
  <div class="col-lg-4">
    <div class="card shadow-soft p-4">
      <h4 class="mb-3">📊 Last 7 Days</h4>
      <div class="d-flex justify-content-between"><span>Total issues</span><b>{s7["total"]}</b></div>
      <div class="d-flex justify-content-between"><span>Avg assign (mins)</span><b>{s7["avg_assign"]}</b></div>
      <div class="d-flex justify-content-between"><span>Avg resolve (mins)</span><b>{s7["avg_resolve"]}</b></div>
      <hr>
      <a class="btn btn-outline-dark w-100" href="/principal/report.csv?days=7&key={key_qs()}">Download CSV (7 days)</a>
    </div>

    <div class="card shadow-soft p-4 mt-3">
      <h4 class="mb-3">🗓 Last 30 Days</h4>
      <div class="d-flex justify-content-between"><span>Total issues</span><b>{s30["total"]}</b></div>
      <div class="d-flex justify-content-between"><span>Avg assign (mins)</span><b>{s30["avg_assign"]}</b></div>
      <div class="d-flex justify-content-between"><span>Avg resolve (mins)</span><b>{s30["avg_resolve"]}</b></div>
      <hr>
      <a class="btn btn-primary w-100" href="/principal/report.csv?days=30&key={key_qs()}">Download CSV (30 days)</a>
    </div>
  </div>

  <div class="col-lg-8">
    <div class="card shadow-soft p-4">
      <h4 class="mb-3">Teacher-wise Issues (Top 10, last 30 days)</h4>
      <canvas id="teacherChart"></canvas>
    </div>

    <div class="card shadow-soft p-4 mt-3">
      <h4 class="mb-3">Location-wise Issues (Top 10, last 30 days)</h4>
      <canvas id="locationChart"></canvas>
    </div>
  </div>
</div>

<script>
  const teacherLabels = {json.dumps(t_labels)};
  const teacherValues = {json.dumps(t_values)};
  const locLabels = {json.dumps(l_labels)};
  const locValues = {json.dumps(l_values)};

  new Chart(document.getElementById('teacherChart'), {{
    type: 'bar',
    data: {{ labels: teacherLabels, datasets: [{{ label: 'Issues', data: teacherValues }}] }},
    options: {{ responsive: true, plugins: {{ legend: {{ display: false }} }}, scales: {{ y: {{ beginAtZero: true }} }} }}
  }});

  new Chart(document.getElementById('locationChart'), {{
    type: 'bar',
    data: {{ labels: locLabels, datasets: [{{ label: 'Issues', data: locValues }}] }},
    options: {{ responsive: true, plugins: {{ legend: {{ display: false }} }}, scales: {{ y: {{ beginAtZero: true }} }} }}
  }});
</script>
"""
    return page("Principal", body, nav=True)

@app.get("/principal/report.csv")
def principal_report_csv():
    guard = require_dashboard_key()
    if guard:
        return guard

    days = int(request.args.get("days", "30"))
    issues = filter_by_days(load_issues(), days)

    def gen():
        yield "id,created_at,location,issue,teacher,status,assigned_at,resolved_at\n"
        for i in issues:
            row = [
                i["id"], i["created_at"], i["location_name"], i["issue_text"],
                i["teacher_name"], i["status"], i.get("assigned_at", ""), i.get("resolved_at", "")
            ]
            safe_row = []
            for x in row:
                s = str(x).replace('"', '""')
                safe_row.append(f'"{s}"')
            yield ",".join(safe_row) + "\n"

    filename = f"schoolops_report_{days}days.csv"
    return Response(gen(), mimetype="text/csv",
                    headers={"Content-Disposition": f"attachment; filename={filename}"})

# --------------------------
# ESCALATIONS (Principal Bot)
# --------------------------
def check_escalations(issues):
    changed = False
    now = datetime.now()

    for i in issues:
        if i.get("status") == "NEW" and not i.get("escalated", False):
            created = parse_dt(i.get("created_at", ""))
            if created and (now - created) >= timedelta(minutes=ESCALATION_MINUTES):
                i["escalated"] = True
                changed = True
                msg = (
                    f"🚨 ESCALATION: ISSUE #{i['id']} not assigned in {ESCALATION_MINUTES} mins\n"
                    f"📍 Location: {i['location_name']}\n"
                    f"👤 By: {i['teacher_name']}\n"
                    f"📝 Issue: {i['issue_text']}\n"
                    f"⏱ Created: {i['created_at']}"
                )
                tg_send_principal(msg)

    if changed:
        save_issues(issues)

# --------------------------
# TELEGRAM WEBHOOK (ADMIN BOT)
# --------------------------
@app.get("/tg/admin_webhook")
def tg_admin_webhook_get():
    return {"ok": True, "message": "Admin webhook endpoint is up."}

@app.post("/tg/admin_webhook")
def tg_admin_webhook_post():
    if ADMIN_WEBHOOK_SECRET:
        secret_hdr = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
        if secret_hdr != ADMIN_WEBHOOK_SECRET:
            return {"ok": False, "error": "bad secret"}, 401

    upd = request.get_json(silent=True) or {}

    if "callback_query" in upd:
        cq = upd["callback_query"]
        data = cq.get("data", "")
        callback_id = cq.get("id")

        msg_obj = cq.get("message", {})
        chat_id = str(msg_obj.get("chat", {}).get("id", ""))
        message_id = msg_obj.get("message_id")

        if AO_CHAT_ID and chat_id != str(AO_CHAT_ID):
            tg_api(ADMIN_BOT_TOKEN, "answerCallbackQuery", {
                "callback_query_id": callback_id,
                "text": "Not allowed.",
                "show_alert": True
            })
            return {"ok": True}

        try:
            action, sid = data.split(":")
            issue_id = int(sid)
        except Exception:
            tg_api(ADMIN_BOT_TOKEN, "answerCallbackQuery", {
                "callback_query_id": callback_id,
                "text": "Invalid action.",
                "show_alert": True
            })
            return {"ok": True}

        issues = load_issues()
        updated = None

        for i in issues:
            if i["id"] == issue_id:
                if action == "A" and i["status"] == "NEW":
                    i["status"] = "ASSIGNED"
                    i["assigned_at"] = now_str()
                    updated = i
                elif action == "R" and i["status"] in ["NEW", "ASSIGNED"]:
                    if not i.get("assigned_at"):
                        i["assigned_at"] = now_str()
                    i["status"] = "RESOLVED"
                    i["resolved_at"] = now_str()
                    updated = i
                else:
                    updated = i
                break

        if updated:
            save_issues(issues)

            tg_api(ADMIN_BOT_TOKEN, "answerCallbackQuery", {
                "callback_query_id": callback_id,
                "text": f"Issue #{issue_id} updated ✅"
            })

            tg_api(ADMIN_BOT_TOKEN, "editMessageText", {
                "chat_id": chat_id,
                "message_id": message_id,
                "text": admin_issue_text(updated),
                "reply_markup": admin_keyboard_for(updated)
            })
        else:
            tg_api(ADMIN_BOT_TOKEN, "answerCallbackQuery", {
                "callback_query_id": callback_id,
                "text": "Issue not found.",
                "show_alert": True
            })

    return {"ok": True}

if __name__ == "__main__":
    app.run(debug=True)
