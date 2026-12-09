import { useEffect, useState } from "react";
import "./styles.css";

const API = "http://localhost:8000";
type Agent = "tutor" | "advisor" | "tracker";

interface Tracking {
  title: string;
  progress_pct: number;
  attendance_pct: number;
  avg_score: number | null;
}

const auth = () => ({
  "Content-Type": "application/json",
  Authorization: `Bearer ${localStorage.getItem("token")}`,
});

function Login({ onDone }: { onDone: () => void }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");

  async function submit() {
    const r = await fetch(`${API}/auth/login`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email, password }),
    });
    if (!r.ok) return alert("Login failed");
    localStorage.setItem("token", (await r.json()).token);
    onDone();
  }

  return (
    <div className="card narrow">
      <h2>Welcome to AltCampus</h2>
      <input placeholder="Email" value={email} onChange={(e) => setEmail(e.target.value)} />
      <input type="password" placeholder="Password" value={password}
             onChange={(e) => setPassword(e.target.value)} />
      <button onClick={submit}>Log in</button>
    </div>
  );
}

function TrackingPanel() {
  const [rows, setRows] = useState<Tracking[]>([]);
  useEffect(() => {
    fetch(`${API}/me/tracking`, { headers: auth() }).then((r) => r.json()).then(setRows);
  }, []);

  return (
    <div className="card">
      <h2>My Progress</h2>
      {rows.map((r) => (
        <div key={r.title} className="course-row">
          <strong>{r.title}</strong>
          <div className="bar"><div style={{ width: `${r.progress_pct}%` }} /></div>
          <small>
            Progress {r.progress_pct}% · Attendance {r.attendance_pct}% ·
            Avg score {r.avg_score ?? "n/a"}
          </small>
        </div>
      ))}
    </div>
  );
}

function AIChat() {
  const [agent, setAgent] = useState<Agent>("tutor");
  const [input, setInput] = useState("");
  const [log, setLog] = useState<{ who: string; text: string }[]>([]);
  const [busy, setBusy] = useState(false);

  async function send() {
    if (!input.trim()) return;
    const msg = input;
    setInput("");
    setBusy(true);
    setLog((l) => [...l, { who: "You", text: msg }]);
    const r = await fetch(`${API}/ai/ask`, {
      method: "POST", headers: auth(),
      body: JSON.stringify({ agent, message: msg }),
    });
    const data = await r.json();
    setLog((l) => [...l, { who: agent, text: data.reply ?? "Something went wrong." }]);
    setBusy(false);
  }

  return (
    <div className="card">
      <h2>AI Assistants</h2>
      <select value={agent} onChange={(e) => setAgent(e.target.value as Agent)}>
        <option value="tutor">Tutor</option>
        <option value="advisor">Academic advisor</option>
        <option value="tracker">Progress coach</option>
      </select>
      <div className="chat">
        {log.map((m, i) => (
          <p key={i} className={m.who === "You" ? "me" : "bot"}><b>{m.who}:</b> {m.text}</p>
        ))}
        {busy && <p className="bot">Thinking…</p>}
      </div>
      <input value={input} onChange={(e) => setInput(e.target.value)}
             onKeyDown={(e) => e.key === "Enter" && send()}
             placeholder="Ask anything about your courses…" />
    </div>
  );
}

export default function App() {
  const [loggedIn, setLoggedIn] = useState(!!localStorage.getItem("token"));
  if (!loggedIn) return <Login onDone={() => setLoggedIn(true)} />;
  return (
    <main>
      <h1>AltCampus</h1>
      <TrackingPanel />
      <AIChat />
    </main>
  );
}
