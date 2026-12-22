"""Logins for the shared team portal, and private links for people outside the firm.

Passwords are stored only as salted PBKDF2 hashes. Session, invite and share tokens are
stored only as SHA-256 hashes, so a copy of the database does not let anyone sign in."""
import hashlib
import hmac
import json
import re
import secrets
import threading
import time
from datetime import date, datetime, timedelta
from html import escape

from . import docs
from .store import Problem, is_date, now

ROLES = ["Partner", "Associate", "Analyst", "Viewer"]
ROUNDS = 600_000
SESSION_DAYS, INVITE_DAYS, SHARE_DAYS = 14, 7, 30
SHARE_KINDS = ("founder", "expert", "memo")


def digest(token):
    return hashlib.sha256(str(token).encode("utf-8")).hexdigest()


def hash_password(pw, salt=None):
    salt = salt or secrets.token_hex(16)
    return f"{salt}${hashlib.pbkdf2_hmac('sha256', pw.encode('utf-8'), bytes.fromhex(salt), ROUNDS).hex()}"


NOBODY = hash_password("nobody")  # checked for unknown emails, so timing does not reveal who has an account


def later(days):
    return (datetime.now() + timedelta(days=days)).isoformat(timespec="seconds")


class Accounts:
    def __init__(self, store):
        self.st, self.fails, self.lock = store, {}, threading.Lock()

    # ----- people -----
    def users(self):
        return self.st.q("SELECT id,name,email,role,active FROM users ORDER BY active DESC, name")

    def login(self, email, pw):
        email = str(email or "").strip().lower()
        with self.lock:
            recent = [t for t in self.fails.get(email, []) if time.time() - t < 900]
            self.fails[email] = recent
            if len(recent) >= 8:
                raise Problem("Too many wrong passwords. Try again in 15 minutes, or ask a partner for a reset link.")
        u = self.st.q("SELECT * FROM users WHERE email=? AND active=1", email)
        saved = u[0]["pw"] if u else NOBODY
        ok = hmac.compare_digest(hash_password(str(pw or "")[:500], saved.split("$")[0]), saved)
        if not (u and ok):
            with self.lock:
                self.fails[email].append(time.time())
                if len(self.fails) > 5000:
                    self.fails.clear()
            raise Problem("That email and password do not match")
        self.fails.pop(email, None)
        return self._session(u[0]["id"])

    def _session(self, uid):
        token = secrets.token_urlsafe(32)
        self.st.run("DELETE FROM sessions WHERE expires<?", now())
        self.st.run("INSERT INTO sessions VALUES(?,?,?)", digest(token), uid, later(SESSION_DAYS))
        return token

    def who(self, token):
        r = self.st.q("SELECT u.id,u.name,u.email,u.role FROM sessions s JOIN users u ON u.id=s.user_id "
                      "WHERE s.token=? AND s.expires>? AND u.active=1", digest(token), now()) if token else []
        return r[0] if r else None

    def logout(self, token):
        self.st.run("DELETE FROM sessions WHERE token=?", digest(token))

    def invite(self, role, user_id=None):
        """A link that works once: for a new teammate, or to reset an existing person's password."""
        if role not in ROLES:
            raise Problem("Pick a role")
        token = secrets.token_urlsafe(24)
        self.st.run("INSERT INTO invites VALUES(?,?,?,?)", digest(token), role, user_id, later(INVITE_DAYS))
        return token

    def reset(self, uid):
        u = self.st.q("SELECT role FROM users WHERE id=?", uid)
        if not u:
            raise Problem("That person is not in the team")
        return self.invite(u[0]["role"], uid)

    def look(self, token):
        r = self.st.q("SELECT i.*, u.name, u.email FROM invites i LEFT JOIN users u ON u.id=i.user_id WHERE i.token=? AND i.expires>?", digest(token), now())
        if not r:
            raise Problem("This link has expired or was already used. Ask for a new one.")
        return r[0]

    def join(self, token, name, email, pw):
        inv, pw = self.look(token), str(pw or "")
        if len(pw) < 10:
            raise Problem("Use at least 10 characters for the password")
        with self.st.lock:
            if inv["user_id"]:
                uid = inv["user_id"]
                self.st.run("UPDATE users SET pw=? WHERE id=?", hash_password(pw), uid)
                self.st.run("DELETE FROM sessions WHERE user_id=?", uid)  # signs out every other device
                self.fails.pop(inv["email"], None)
            else:
                name, email = str(name or "").strip()[:80], str(email or "").strip().lower()[:200]
                if not name or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
                    raise Problem("Enter your name and a valid email")
                if self.st.q("SELECT id FROM users WHERE email=?", email):
                    raise Problem("That email already has an account")
                uid = self.st.run("INSERT INTO users(name,email,role,pw,active,created) VALUES(?,?,?,?,1,?)", name, email, inv["role"], hash_password(pw), now())
            self.st.run("DELETE FROM invites WHERE token=?", digest(token))
        return self._session(uid)

    def first_link(self):
        """While nobody has an account, the server prints one link that creates the first partner."""
        if self.st.q("SELECT id FROM users LIMIT 1"):
            return None
        self.st.run("DELETE FROM invites")
        return self.invite("Partner")

    def change(self, uid, role=None, active=None):
        u = self.st.q("SELECT * FROM users WHERE id=?", uid)
        if not u or (role is not None and role not in ROLES):
            raise Problem("That person or role does not exist")
        role = role or u[0]["role"]
        active = u[0]["active"] if active is None else int(bool(active))
        others = self.st.q("SELECT id FROM users WHERE role='Partner' AND active=1 AND id!=?", uid)
        if not others and (role != "Partner" or not active):
            raise Problem("The portal needs at least one active partner")
        self.st.run("UPDATE users SET role=?, active=? WHERE id=?", role, active, uid)
        if not active:
            self.st.run("DELETE FROM sessions WHERE user_id=?", uid)

    # ----- links for founders, experts and readers outside the firm -----
    def share(self, cid, kind, name, data):
        c = self.st.company(cid, light=True)
        name = str(name or "").strip()[:80]
        if kind not in SHARE_KINDS or not name:
            raise Problem("Say who the link is for")
        d = {"message": str(data.get("message") or "").strip()[:2000]}
        if kind == "founder":
            asked = {k["question"] for k in c["checks"]}
            d["questions"] = [q for q in data.get("questions", []) if q in asked][:40]
            if not d["questions"]:
                raise Problem("Pick at least one question")
            d["reply_by"] = data.get("reply_by") or ""
            if d["reply_by"] and not is_date(d["reply_by"]):
                raise Problem("Pick a valid date")
        if kind == "expert":
            d["questions"] = [q.strip()[:400] for q in str(data.get("ask") or "").split("\n") if q.strip()][:12]
            if not d["questions"]:
                raise Problem("Write at least one question for the expert")
        token = secrets.token_urlsafe(24)
        self.st.run("INSERT INTO shares(token,company_id,kind,name,data,created,expires) VALUES(?,?,?,?,?,?,?)", digest(token), cid, kind, name,
                    json.dumps(d, ensure_ascii=False), now(), later(SHARE_DAYS))
        self.st.log(cid, f"Made a {({'founder': 'question', 'expert': 'review', 'memo': 'memo'})[kind]} link for {name}")
        return token

    def shares(self, cid):
        return [{"id": r["id"], "kind": r["kind"], "name": r["name"], "created": r["created"], "expires": r["expires"], "sent": json.loads(r["data"]).get("sent", ""),
                 "opened": r["opened"]} for r in self.st.q("SELECT * FROM shares WHERE company_id=? AND expires>? ORDER BY id DESC", cid, now())]

    def end_share(self, cid, sid):
        self.st.run("DELETE FROM shares WHERE id=? AND company_id=?", sid, cid)

    def open_share(self, token):
        r = self.st.q("SELECT * FROM shares WHERE token=? AND expires>?", digest(token), now())
        if not r:
            raise Problem("This link has expired or was switched off. Ask the person who sent it for a new one.")
        s = {**r[0], "data": json.loads(r[0]["data"])}
        if not s["opened"]:
            self.st.run("UPDATE shares SET opened=? WHERE id=?", now(), s["id"])
        return s

    def share_view(self, token):
        """Exactly what an outsider may see: never comments, status, notes or other people's answers."""
        s = self.open_share(token)
        c = self.st.company(s["company_id"], light=True)
        d = s["data"]
        return {"kind": s["kind"], "name": s["name"], "company": c["name"], "firm": self.st.settings()["firm"] or "The investment team",
                "one_liner": c["one_liner"] if s["kind"] == "expert" else "", "message": d["message"], "questions": d.get("questions", []),
                "answers": d.get("answers", {}), "conflict": d.get("conflict", ""), "reply_by": d.get("reply_by", ""), "sent": d.get("sent", ""), "expires": s["expires"]}

    def share_save(self, token, b):
        with self.st.lock:
            s = self.open_share(token)
            if s["kind"] == "memo":
                raise Problem("This link is for reading only")
            d, cid = s["data"], s["company_id"]
            given = b.get("answers") if isinstance(b.get("answers"), dict) else {}
            d["answers"] = {q: str(given.get(q) or "").strip()[:6000] for q in d["questions"]}
            d["conflict"] = str(b.get("conflict") or "").strip()[:1000]
            if b.get("send"):
                if not any(d["answers"].values()):
                    raise Problem("Answer at least one question first")
                if s["kind"] == "expert" and not d["conflict"]:
                    raise Problem("Say whether you have any link to this company, even if the answer is none")
                first, d["sent"] = not d.get("sent"), now()
                self.st.me.user = {"id": 0, "name": s["name"], "role": "Guest"}
                if s["kind"] == "founder":
                    self._founder(cid, s, d)
                    if first:
                        self.st.add_task(f"Reply to {s['name']}, who answered your questions", d["reply_by"] or (date.today() + timedelta(days=7)).isoformat(), cid)
                else:
                    html = f"<p><strong>Link to the company, in their words:</strong> {escape(d['conflict'])}</p>" + "".join(
                        f"<h2>{escape(q)}</h2>" + "".join(f"<p>{escape(p)}</p>" for p in a.split("\n") if p.strip()) for q, a in d["answers"].items() if a)
                    old = d.get("note_id") if self.st.q("SELECT id FROM notes WHERE id=?", d.get("note_id") or 0) else None
                    d["note_id"] = self.st.save_note(cid, old, f"Review by {s['name']}", "Expert call", docs.clean(html))
            self.st.run("UPDATE shares SET data=? WHERE id=?", json.dumps(d, ensure_ascii=False), s["id"])
        return {"sent": d.get("sent", "")}

    def _founder(self, cid, s, d):
        def change(data):
            for k in data.get("checks", []):
                text = d["answers"].get(k["question"])
                if text:
                    k["answers"] = [a for a in k.get("answers", []) if a["share"] != s["id"]] + [{"share": s["id"], "by": s["name"], "text": text, "at": now()}]
        self.st.patch(cid, change)
        self.st.log(cid, f"Answered {sum(bool(x) for x in d['answers'].values())} questions through their link")
