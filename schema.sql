CREATE TYPE user_role AS ENUM (
  'student','instructor','ta','admissions','registrar',
  'placement','counselor','admin'
);

CREATE TABLE users (
  id            SERIAL PRIMARY KEY,
  full_name     TEXT NOT NULL,
  email         TEXT UNIQUE NOT NULL,
  password_hash TEXT NOT NULL,
  role          user_role NOT NULL DEFAULT 'student',
  created_at    TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE courses (
  id            SERIAL PRIMARY KEY,
  code          TEXT UNIQUE NOT NULL,
  title         TEXT NOT NULL,
  description   TEXT,
  credits       INT DEFAULT 3,
  instructor_id INT REFERENCES users(id)
);

CREATE TABLE lessons (
  id         SERIAL PRIMARY KEY,
  course_id  INT REFERENCES courses(id) ON DELETE CASCADE,
  title      TEXT NOT NULL,
  content    TEXT,
  video_url  TEXT,
  position   INT NOT NULL
);

CREATE TABLE enrollments (
  id         SERIAL PRIMARY KEY,
  student_id INT REFERENCES users(id),
  course_id  INT REFERENCES courses(id),
  status     TEXT DEFAULT 'active',
  UNIQUE (student_id, course_id)
);

CREATE TABLE lesson_progress (
  student_id   INT REFERENCES users(id),
  lesson_id    INT REFERENCES lessons(id),
  completed_at TIMESTAMPTZ DEFAULT now(),
  PRIMARY KEY (student_id, lesson_id)
);

CREATE TABLE assignments (
  id        SERIAL PRIMARY KEY,
  course_id INT REFERENCES courses(id),
  title     TEXT NOT NULL,
  due_date  TIMESTAMPTZ,
  max_score INT DEFAULT 100
);

CREATE TABLE submissions (
  id            SERIAL PRIMARY KEY,
  assignment_id INT REFERENCES assignments(id),
  student_id    INT REFERENCES users(id),
  content       TEXT,
  score         INT,
  ai_feedback   TEXT,
  submitted_at  TIMESTAMPTZ DEFAULT now(),
  UNIQUE (assignment_id, student_id)
);

CREATE TABLE attendance (
  id         SERIAL PRIMARY KEY,
  student_id INT REFERENCES users(id),
  course_id  INT REFERENCES courses(id),
  date       DATE NOT NULL,
  present    BOOLEAN NOT NULL,
  UNIQUE (student_id, course_id, date)
);

CREATE TABLE job_postings (
  id          SERIAL PRIMARY KEY,
  company     TEXT NOT NULL,
  title       TEXT NOT NULL,
  description TEXT,
  posted_by   INT REFERENCES users(id)
);

CREATE TABLE ai_conversations (
  id         SERIAL PRIMARY KEY,
  student_id INT REFERENCES users(id),
  agent      TEXT NOT NULL,   -- tutor | advisor | tracker
  message    TEXT NOT NULL,
  reply      TEXT NOT NULL,
  created_at TIMESTAMPTZ DEFAULT now()
);

-- Student tracking: one row per student per course
CREATE VIEW student_tracking AS
SELECT
  e.student_id,
  e.course_id,
  COALESCE(ROUND(100.0 * (SELECT COUNT(*) FROM lesson_progress lp
        JOIN lessons l ON l.id = lp.lesson_id
        WHERE lp.student_id = e.student_id AND l.course_id = e.course_id)
        / NULLIF((SELECT COUNT(*) FROM lessons WHERE course_id = e.course_id),0), 1), 0) AS progress_pct,
  COALESCE(ROUND(100.0 * (SELECT COUNT(*) FROM attendance a
        WHERE a.student_id = e.student_id AND a.course_id = e.course_id AND a.present)
        / NULLIF((SELECT COUNT(*) FROM attendance a
        WHERE a.student_id = e.student_id AND a.course_id = e.course_id),0), 1), 100) AS attendance_pct,
  (SELECT ROUND(AVG(s.score),1) FROM submissions s
        JOIN assignments a ON a.id = s.assignment_id
        WHERE s.student_id = e.student_id AND a.course_id = e.course_id) AS avg_score
FROM enrollments e;
