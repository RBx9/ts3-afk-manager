"""TeamSpeak 3 ServerQuery transport and per-connection AFK policy."""
import re
import socket
import time
from dataclasses import dataclass

ESC = dict(zip("\\ /|\a\b\f\n\r\t\v", "\\s/pabfnrtv"))
REV = {v: k for k, v in ESC.items()}


def escape(value):
    return "".join("\\" + ESC[c] if c in ESC else c for c in str(value))


def decode(value):
    return re.sub(r"\\(.)", lambda m: REV.get(m[1], m[0]), value)


def fields(row):
    return {k: decode(v) for k, _, v in (p.partition("=") for p in row.split())}


class Rejected(Exception):
    pass


class Query:
    def __init__(self, host, port):
        self.sock = socket.create_connection((host, port), timeout=10)
        self.stream = self.sock.makefile("rb")

    def close(self):
        self.stream.close()
        self.sock.close()

    def line(self):
        data = self.stream.readline(2**21)
        if not data.endswith(b"\n"):
            raise ConnectionError("Incomplete ServerQuery reply")
        return data.decode("utf8", "replace").strip()

    def login(self, cfg):
        if self.line() != "TS3":
            raise Rejected("Expected a TS3 ServerQuery greeting. Check the port.")
        self.line()
        self.send("login", client_login_name=cfg["user"], client_login_password=cfg["password"])
        self.send("use", sid=cfg["sid"])

    def send(self, command, **params):
        args = [command] + [f"{k}={escape(v)}" for k, v in params.items()]
        self.sock.sendall((" ".join(args) + "\n").encode())
        rows = []
        while True:
            line = self.line()
            if line.startswith("error "):
                reply = fields(line)
                if reply.get("id") != "0":
                    raise Rejected(f"{command}: {reply.get('msg', 'Rejected')} ({reply.get('id', '?')})")
                return rows
            if line and not line.startswith("notify"):
                rows.extend(fields(row) for row in line.split("|") if row)


def ids(raw):
    if not raw.strip():
        return set()
    parts = [x.strip() for x in raw.split(",")]
    if any(not x.isdecimal() or int(x) < 1 for x in parts):
        raise ValueError("Use comma-separated positive IDs.")
    return {int(x) for x in parts}


@dataclass(frozen=True)
class Rules:
    target: int
    limit: int
    warning: int
    groups: set
    ignored: set
    poke: bool
    restore: bool
    preview: bool

    @classmethod
    def read(cls, cfg):
        cid, limit, warning = (int(cfg[k]) for k in ("cid", "time", "warning"))
        if cid < 1 or limit < 10 or not 0 <= warning < limit:
            raise ValueError("Choose a positive channel ID, timeout ≥ 10s and warning below timeout.")
        return cls(cid, limit, warning, ids(cfg["exempt"]), ids(cfg["ignored"]),
                   cfg["poke"], cfg["restore"], cfg["preview"])


class Policy:
    def __init__(self):
        self.moved = {}
        self.warned = set()
        self.retry = {}

    def scan(self, clients, rules, query, emit, stop, current=None):
        rows = []
        seen = set()
        now = time.monotonic()
        for c in clients:
            if stop.is_set() or (current and current() != rules):
                return
            if c.get("client_type") != "0":
                continue
            try:
                clid, cid = int(c["clid"]), int(c["cid"])
                idle = int(c["client_idle_time"]) // 1000
                groups = ids(c["client_servergroups"])
                if not groups or min(clid, cid) < 1 or idle < 0:
                    raise ValueError
            except (ValueError, KeyError):
                emit("log", "Skipped incomplete client record.")
                continue
            name = c.get("client_nickname", "Guest")
            uid = c.get("client_unique_identifier")
            key = (clid, uid or name)
            seen.add(key)
            if cid != rules.target or not rules.restore:
                self.moved.pop(key, None)
            if idle < rules.limit - rules.warning or cid == rules.target:
                self.warned.discard(key)
            action, dest = None, None
            state = "Active"
            if groups & rules.groups or cid in rules.ignored:
                state = "Exempt"
                self.moved.pop(key, None)
            elif cid == rules.target:
                state = "AFK"
                if key in self.moved and self.moved[key] not in rules.ignored and idle < 10:
                    action, dest = "Return", self.moved[key]
            elif idle >= rules.limit:
                action, dest = "Move", rules.target
            elif rules.warning and idle >= rules.limit - rules.warning:
                state = "Warning"
                if key not in self.warned:
                    action = "Warn"
            if action and rules.preview:
                state = "Would " + action.lower()
            elif action and self.retry.get(key, 0) > now:
                state = "Retry later"
            elif action and not stop.is_set():
                try:
                    if action == "Warn":
                        query.send("clientpoke", clid=clid, msg=f"AFK move in {rules.limit-idle}s")
                        self.warned.add(key)
                        emit("log", f"Warned {name}")
                    else:
                        query.send("clientmove", clid=clid, cid=dest)
                        state = "Moved" if action == "Move" else "Returned"
                        emit("move", f"{state} {name} → channel {dest}")
                        if action == "Move" and rules.restore and uid:
                            self.moved[key] = cid
                        else:
                            self.moved.pop(key, None)
                        if action == "Move" and rules.poke:
                            try:
                                query.send("clientpoke", clid=clid, msg="Moved to AFK due to inactivity.")
                            except Rejected as e:
                                emit("log", str(e))
                except Rejected as e:
                    state = "Rejected"
                    self.retry[key] = now + 60
                    emit("log", f"{name} • {e}")
                if stop.wait(0.55):
                    break
            rows.append((name, cid, idle, state))
        self.warned.intersection_update(seen)
        self.moved = {k: v for k, v in self.moved.items() if k in seen}
        self.retry = {k: v for k, v in self.retry.items() if k in seen and v > now}
        emit("rows", rows)


def run(cfg, get_rules, emit, stop):
    delay = 3
    try:
        while not stop.is_set():
            q = None
            try:
                emit("status", "Connecting")
                q = Query(cfg["host"], int(cfg["port"]))
                q.login(cfg)
                policy = Policy()
                groups = {}
                try:
                    groups = {int(g["sgid"]): g["name"] for g in q.send("servergrouplist")}
                except Rejected as e:
                    emit("log", str(e))
                channels = None
                previous = None
                refresh = 0
                while not stop.is_set():
                    rules = get_rules()
                    if rules != previous or time.monotonic() >= refresh:
                        channels = {int(c["cid"]): c["channel_name"] for c in q.send("channellist")}
                        emit("catalog", (channels, groups))
                        refresh = time.monotonic() + 60
                        previous = rules
                    valid = rules.target in channels
                    if not valid and not rules.preview:
                        raise Rejected("AFK channel missing. Connect in preview to choose a channel.")
                    clients = q.send("clientlist -times -groups -uid")
                    delay = 3
                    emit("status", "Preview" if rules.preview else "Online")
                    policy.scan(clients, rules, q, emit, stop, get_rules)
                    stop.wait(5)
            except (OSError, ConnectionError) as e:
                if stop.is_set():
                    break
                emit("status", "Reconnecting")
                emit("rows", [])
                emit("log", f"{e} • Retrying in {delay}s")
            except (Rejected, ValueError, KeyError) as e:
                emit("log", str(e))
                break
            finally:
                if q:
                    q.close()
            stop.wait(delay)
            delay = min(60, delay * 2)
    finally:
        emit("status", "Offline")
