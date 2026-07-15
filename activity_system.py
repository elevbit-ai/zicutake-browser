import json
import os
import threading
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

DATA_DIR = Path(os.environ.get("LOCALAPPDATA", "")) / "Zicutake Browser"
ACTIVITY_LOG = DATA_DIR / "activity_log.jsonl"
NAV_CACHE = DATA_DIR / "navigation_cache.json"
LOGIN_REGISTRY = DATA_DIR / "login_registry.json"
SESSION_CACHE = DATA_DIR / "session_cache.json"
CACHE_PAGES = DATA_DIR / "page_cache"
SETTINGS_FILE = DATA_DIR / "settings.json"


class ActivitySystem:
    def __init__(self):
        self._lock = threading.Lock()
        self._ensure_dirs()

    def _ensure_dirs(self):
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        CACHE_PAGES.mkdir(parents=True, exist_ok=True)
        for path, default in (
            (NAV_CACHE, []),
            (LOGIN_REGISTRY, []),
            (SESSION_CACHE, {"sessions": [], "last_boot": None}),
        ):
            if not path.exists():
                path.write_text(json.dumps(default, ensure_ascii=False, indent=2), encoding="utf-8")

    def _now(self):
        return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    def _append_log(self, event_type, payload):
        entry = {"ts": self._now(), "type": event_type, **payload}
        with self._lock:
            with open(ACTIVITY_LOG, "a", encoding="utf-8") as handle:
                handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
        return entry

    def _read_json(self, path, default):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return default

    def _write_json(self, path, data):
        with self._lock:
            path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    def log_event(self, event_type, message="", extra=None):
        payload = {"message": message}
        if extra:
            payload["extra"] = extra
        return self._append_log(event_type, payload)

    def log_navigation(self, url, action="visit", title=""):
        host = urlparse(url).netloc or url
        cache = self._read_json(NAV_CACHE, [])
        found = next((item for item in cache if item.get("url") == url), None)
        if found:
            found["visit_count"] = found.get("visit_count", 0) + 1
            found["last_visit"] = self._now()
            found["title"] = title or found.get("title", "")
            found["action"] = action
        else:
            cache.insert(
                0,
                {
                    "url": url,
                    "host": host,
                    "title": title,
                    "first_visit": self._now(),
                    "last_visit": self._now(),
                    "visit_count": 1,
                    "action": action,
                },
            )
        cache = cache[:500]
        self._write_json(NAV_CACHE, cache)
        self._append_log("navigation", {"url": url, "host": host, "action": action, "title": title})
        self._touch_session(url, host, action)
        return {"ok": True, "url": url}

    def _touch_session(self, url, host, action):
        data = self._read_json(SESSION_CACHE, {"sessions": [], "last_boot": None})
        sessions = data.get("sessions", [])
        found = next((s for s in sessions if s.get("host") == host), None)
        if found:
            found["last_url"] = url
            found["last_action"] = action
            found["last_seen"] = self._now()
            found["hits"] = found.get("hits", 0) + 1
        else:
            sessions.insert(
                0,
                {
                    "host": host,
                    "last_url": url,
                    "last_action": action,
                    "first_seen": self._now(),
                    "last_seen": self._now(),
                    "hits": 1,
                },
            )
        data["sessions"] = sessions[:300]
        data["last_boot"] = self._now()
        self._write_json(SESSION_CACHE, data)

    def log_login(self, data):
        url = (data or {}).get("url", "")
        host = (data or {}).get("host") or urlparse(url).netloc
        username = (data or {}).get("username", "").strip()
        page_title = (data or {}).get("title", "")

        registry = self._read_json(LOGIN_REGISTRY, [])
        found = next(
            (
                item
                for item in registry
                if item.get("host") == host and item.get("username") == username
            ),
            None,
        )
        if found:
            found["last_login"] = self._now()
            found["login_count"] = found.get("login_count", 0) + 1
            found["url"] = url
            found["title"] = page_title
        else:
            registry.insert(
                0,
                {
                    "host": host,
                    "username": username,
                    "url": url,
                    "title": page_title,
                    "first_login": self._now(),
                    "last_login": self._now(),
                    "login_count": 1,
                },
            )
        self._write_json(LOGIN_REGISTRY, registry[:300])
        self._append_log(
            "login",
            {
                "host": host,
                "username": username,
                "url": url,
                "title": page_title,
                "note": "Senha nao armazenada por seguranca",
            },
        )
        return {"ok": True}

    def cache_page_meta(self, url, title="", size=0):
        host = urlparse(url).netloc or "local"
        safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in host)[:80]
        meta_path = CACHE_PAGES / f"{safe}.meta.json"
        meta = {
            "url": url,
            "title": title,
            "cached_at": self._now(),
            "size": size,
        }
        with self._lock:
            meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        self.log_event("cache", f"Meta cache: {url}", {"host": host})
        return {"ok": True}

    def get_summary(self):
        logins = self._read_json(LOGIN_REGISTRY, [])
        nav = self._read_json(NAV_CACHE, [])
        sessions = self._read_json(SESSION_CACHE, {"sessions": []})
        log_lines = 0
        if ACTIVITY_LOG.exists():
            log_lines = sum(1 for _ in open(ACTIVITY_LOG, encoding="utf-8"))
        return {
            "data_dir": str(DATA_DIR),
            "total_events": log_lines,
            "total_navigations": len(nav),
            "total_logins": len(logins),
            "total_sessions": len(sessions.get("sessions", [])),
            "recent_nav": nav[:15],
            "recent_logins": logins[:15],
            "recent_sessions": sessions.get("sessions", [])[:15],
        }

    def get_navigation_cache(self):
        return self._read_json(NAV_CACHE, [])

    def open_data_folder(self):
        os.startfile(str(DATA_DIR))
        return {"ok": True, "path": str(DATA_DIR)}

    def get_setting(self, key, default=None):
        try:
            data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            return data.get(key, default)
        except Exception:
            return default

    def set_setting(self, key, value):
        try:
            data = {}
            if SETTINGS_FILE.exists():
                data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            data[key] = value
            SETTINGS_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            return True
        except Exception:
            return False

    def on_app_start(self):
        self.log_event("system", "Zicutake Browser iniciado")
        data = self._read_json(SESSION_CACHE, {"sessions": [], "last_boot": None})
        data["last_boot"] = self._now()
        self._write_json(SESSION_CACHE, data)