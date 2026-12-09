import os
from datetime import datetime, timedelta
from contextlib import contextmanager

import jwt
import psycopg2
import psycopg2.extras
from anthropic import Anthropic
from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from passlib.hash import bcrypt
from pydantic import BaseModel

SECRET = os.environ["JWT_SECRET"]
DB_URL = os.environ["DATABASE_URL"]
ai = Anthropic()  # reads ANTHROPIC_API_KEY
MODEL = "claude-sonnet-4-6"

app = FastAPI(title="AltCampus API")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173"],
                   allow_methods=["*"], allow_headers=["*"])
bearer = HTTPBearer()


@contextmanager
def db():
    conn = psycopg2.connect(DB_URL, cursor_factory=psycopg2.extras.RealDictCursor)
    try:
        yield conn.cursor()
        conn.commit()
    finally:
        conn.close()


# ---------- Auth & roles ----------
class Register(BaseModel):
    full_name: str
    email: str
    password: str

class Login(BaseModel):
    email: str
    password: str

def make_token(user):
    payload = {"sub": user["id"], "role": user["role"],
               "exp": datetime.utcnow() + timedelta(hours=12)}
    return jwt.encode(payload, SECRET, algorithm="HS256")

def current_user(cred: HTTPAuthorizationCredentials = Depends(bearer)):
    try:
        return jwt.decode(cred.credentials, SECRET, algorithms=["HS256"])
    except jwt.PyJWTError:
        raise HTTPException(401, "Invalid or expired token")

def require(*roles):
    def check(user=Depends(current_user)):
        if user["role"] not in roles:
            raise HTTPException(403, "Not allowed for your role")
        return user
    return check


@app.post("/auth/register")
def register(body: Register):
    with db() as cur:
        cur.execute("SELECT 1 FROM users WHERE email=%s", (body.email,))
        if cur.fetchone():
            raise HTTPException(400, "Email already registered")
        cur.execute(
            "INSERT INTO users (full_name,email,password_hash) VALUES (%s,%s,%s) RETURNING *",
            (body.full_name, body.email, bcrypt.hash(body.password)))
        return {"token": make_token(cur.fetchone())}

@app.post("/auth/login")
def login(body: Login):
    with db() as cur:
        cur.execute("SELECT * FROM users WHERE email=%s", (body.email,))
        user = cur.fetchone()
    if not user or not bcrypt.verify(body.password, user["password_hash"]):
        raise HTTPException(401, "Wrong email or password")
    return {"token": make_token(user), "role": user["role"]}


# ---------- Courses & enrollment ----------
@app.get("/courses")
def list_courses():
    with db() as cur:
        cur.execute("SELECT * FROM courses ORDER BY code")
        return cur.fetchall()

@app.post("/courses/{course_id}/enroll")
def enroll(course_id: int, user=Depends(require("student"))):
    with db() as cur:
        cur.execute("""INSERT INTO enrollments (student_id,course_id)
                       VALUES (%s,%s) ON CONFLICT DO NOTHING""", (user["sub"], course_id))
    return {"enrolled": True}

@app.post("/lessons/{lesson_id}/complete")
def complete_lesson(lesson_id: int, user=Depends(require("student"))):
    with db() as cur:
        cur.execute("""INSERT INTO lesson_progress (student_id,lesson_id)
                       VALUES (%s,%s) ON CONFLICT DO NOTHING""", (user["sub"], lesson_id))
    return {"completed": True}


# ---------- Student tracking ----------
@app.get("/me/tracking")
def my_tracking(user=Depends(require("student"))):
    with db() as cur:
        cur.execute("""SELECT t.*, c.title FROM student_tracking t
                       JOIN courses c ON c.id=t.course_id
                       WHERE t.student_id=%s""", (user["sub"],))
        return cur.fetchall()

@app.get("/staff/at-risk")
def at_risk(user=Depends(require("instructor", "ta", "counselor", "admin"))):
    """Students with low attendance, low progress or low grades."""
    with db() as cur:
        cur.execute("""SELECT u.full_name, c.title, t.*
                       FROM student_tracking t
                       JOIN users u ON u.id=t.student_id
                       JOIN courses c ON c.id=t.course_id
                       WHERE t.attendance_pct < 75
                          OR t.progress_pct < 30
                          OR COALESCE(t.avg_score,100) < 50""")
        return cur.fetchall()

@app.post("/staff/attendance")
def mark_attendance(student_id: int, course_id: int, present: bool,
                    user=Depends(require("instructor", "ta"))):
    with db() as cur:
        cur.execute("""INSERT INTO attendance (student_id,course_id,date,present)
                       VALUES (%s,%s,CURRENT_DATE,%s)
                       ON CONFLICT (student_id,course_id,date)
                       DO UPDATE SET present=EXCLUDED.present""",
                    (student_id, course_id, present))
    return {"ok": True}


# ---------- Jobs / placement ----------
@app.get("/jobs")
def jobs():
    with db() as cur:
        cur.execute("SELECT * FROM job_postings ORDER BY id DESC")
        return cur.fetchall()

@app.post("/jobs")
def post_job(company: str, title: str, description: str,
             user=Depends(require("placement", "admin"))):
    with db() as cur:
        cur.execute("""INSERT INTO job_postings (company,title,description,posted_by)
                       VALUES (%s,%s,%s,%s) RETURNING id""",
                    (company, title, description, user["sub"]))
        return cur.fetchone()


# ---------- AI agents ----------
AGENTS = {
    "tutor": "You are a patient AI tutor at AltCampus. Explain step by step, "
             "use simple examples, and check the student's understanding. "
             "Guide them to answers rather than just giving them.",
    "advisor": "You are an academic advisor at AltCampus. Help with course "
               "choices, study plans and career direction, using the student data given.",
    "tracker": "You are a student-success agent. Given tracking data, point out "
               "risks kindly and suggest 2-3 concrete next steps.",
}

class AskAI(BaseModel):
    agent: str
    message: str

@app.post("/ai/ask")
def ask_ai(body: AskAI, user=Depends(require("student"))):
    if body.agent not in AGENTS:
        raise HTTPException(400, "Unknown agent")

    with db() as cur:
        cur.execute("""SELECT c.title, t.progress_pct, t.attendance_pct, t.avg_score
                       FROM student_tracking t JOIN courses c ON c.id=t.course_id
                       WHERE t.student_id=%s""", (user["sub"],))
        context = cur.fetchall()
        cur.execute("""SELECT message, reply FROM ai_conversations
                       WHERE student_id=%s AND agent=%s
                       ORDER BY id DESC LIMIT 5""", (user["sub"], body.agent))
        history = list(reversed(cur.fetchall()))

    messages = []
    for h in history:
        messages += [{"role": "user", "content": h["message"]},
                     {"role": "assistant", "content": h["reply"]}]
    messages.append({"role": "user", "content": body.message})

    result = ai.messages.create(
        model=MODEL, max_tokens=800,
        system=f"{AGENTS[body.agent]}\n\nStudent data: {context}",
        messages=messages)
    reply = result.content[0].text

    with db() as cur:
        cur.execute("""INSERT INTO ai_conversations (student_id,agent,message,reply)
                       VALUES (%s,%s,%s,%s)""",
                    (user["sub"], body.agent, body.message, reply))
    return {"reply": reply}
