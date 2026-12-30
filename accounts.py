"""World-scoped player credentials. Never attach credentials to simulation data."""

import hashlib
import secrets
from time import time

from domain import find_user, require, text
from store import read, uid

COOKIE = "npc_player"
FILE = "config/players.json"


def digest(value, salt):
    return hashlib.pbkdf2_hmac("sha256", value.encode(), salt.encode(), 600000).hex()


def credential(value):
    text(value, 256, True)
    require(len(value.strip()) >= 10, "Use at least 10 characters")
    salt = uid()
    return dict(salt=salt, hash=digest(value, salt))


def matches(record, value):
    text(value, 256, True)
    actual = digest(value, record.get("salt", "missing"))
    return secrets.compare_digest(record.get("hash", ""), actual)


class Accounts:
    def __init__(self, db):
        self.db = db
        self.records = read(db.root / FILE, {})
        self.sessions = {}
        self.failures = {}

    def scope(self, d):
        return d["world"]["id"]

    def records_for(self, d):
        return self.records.setdefault(self.scope(d), {})

    def store(self):
        self.db.commit({FILE: self.records})

    def overview(self, d):
        records = self.records_for(d)
        return dict(
            pending=[dict(id=k, name=v["name"]) for k, v in records.items() if v.get("pending")],
            status={k: self.status(records.get(k, {})) for k in d["users"]},
        )

    @staticmethod
    def status(record):
        if "expires" in record:
            return "One-time password issued" if record["expires"] > time() else "Reset required"
        return "Approved" if "hash" in record else "Password required"

    def revoke(self, d, key):
        for token, session in list(self.sessions.items()):
            if session[:2] == (self.scope(d), key):
                del self.sessions[token]

    def administer(self, d, body, save):
        key = text(body.get("id"), 60, True)
        action = body.get("action")
        records = self.records_for(d)
        if action in ("approve", "decline"):
            require(records.get(key, {}).get("pending"), "Registration no longer pending", 409)
            if action == "decline":
                del records[key]
                self.store()
                return {}
            name = records[key]["name"]
            require(not find_user(d, name), "Name already taken", 409)
            records[key].pop("pending")
            d["users"][key] = dict(id=key, name=name, inventory={}, location="")
            save(d, {FILE: self.records})
            return {}
        require(action == "reset" and key in d["users"], "Unknown player or operation", 404)
        value = secrets.token_urlsafe(18)
        records[key] = dict(credential(value), expires=time() + 1800)
        self.store()
        self.revoke(d, key)
        return dict(temporary_password=value)

    def check(self, d, req, username, reset=False):
        session = self.sessions.get(req.cookies.get(COOKIE))
        require(session and session[2] > time() and session[0] == self.scope(d),
                "Sign in to this world", 401)
        user = find_user(d, username)
        require(user and session[1] == user["id"], "Sign in as this player", 403)
        require(session[3] == reset, "Complete your password reset" if session[3] else "Sign in again", 401)
        return user

    def issue(self, d, req, response, user, reset=False):
        ttl = 600 if reset else 43200
        token = secrets.token_urlsafe(32)
        self.sessions.pop(req.cookies.get(COOKIE), None)
        self.sessions[token] = (self.scope(d), user["id"], time() + ttl, reset)
        response.set_cookie(COOKIE, token, httponly=True, samesite="strict",
                            secure=req.url.scheme == "https", max_age=ttl)
        return dict(name=user["name"], id=user["id"], reset=reset)

    def handle(self, d, op, b, req, response):
        if op == "logout":
            self.sessions.pop(req.cookies.get(COOKIE), None)
            response.delete_cookie(COOKIE)
            return {}
        name = text(b.get("username"), 60, True)
        records = self.records_for(d)
        self.sessions = {k:v for k,v in self.sessions.items() if v[2] > time()}
        ip = req.client.host
        attempts = self.failures[ip] = [t for t in self.failures.get(ip, []) if time()-t < 60]
        require(len(attempts) < 10, "Wait a minute before trying again", 429)
        user = find_user(d, name)
        value = b.get("password")
        if op == "register":
            attempts.append(time())
            require(not user and not any(r.get("pending") and r["name"].casefold() == name.casefold()
                                         for r in records.values()), "Username unavailable", 409)
            records[uid()] = dict(credential(value), name=name, pending=True)
            self.store()
            return dict(pending=True)
        if op == "login":
            record = records.get(user["id"], {}) if user else {}
            if not matches(record, value) or record.get("expires", time()+1) <= time():
                attempts.append(time())
                require(False, "Check your credentials and administrator approval", 401)
            reset = "expires" in record
            if reset:
                # Consume the secret before issuing a narrowly scoped reset session.
                records[user["id"]] = dict(record, expires=0)
                self.store()
                self.revoke(d, user["id"])
            return self.issue(d, req, response, user, reset)
        require(op in ("change", "reset"), "Unknown account operation", 404)
        user = self.check(d, req, name, reset=op == "reset")
        key = user["id"]
        if op == "change" and not matches(records[key], b.get("current_password")):
            attempts.append(time())
            require(False, "Incorrect current password", 403)
        require(not matches(records[key], value), "Choose a different password")
        records[key] = credential(value)
        self.store()
        self.revoke(d, key)
        return self.issue(d, req, response, user)
