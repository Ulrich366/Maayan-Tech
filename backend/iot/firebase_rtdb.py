"""
MECITECH Firebase Realtime Database client.

Reads live pressure only from /network/{id}/nodes/{node}/live and
/network/{id}/gateway. Never downloads history trees, and never writes
nodes/ or gateway/.
"""

from __future__ import annotations

import os
import re
import threading
import time
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import httpx
from loguru import logger


DEFAULT_RTDB_URL = (
    "https://water-pressure-b2d24-default-rtdb.asia-southeast1.firebasedatabase.app"
)
DEFAULT_API_KEY = "AIzaSyDNBcOo8fDA3vg39hflJnLzVkkM7blDb-Q"
DEFAULT_NETWORK_ID = "01"
DEFAULT_CITY_MAP = "douala:01"
DEFAULT_NODE_MAP = "node1:J1,node2:J2"
STALE_MS = int(os.getenv("FIREBASE_STALE_MS", str(3 * 60 * 1000)))
# MECITECH nodes often refresh live.t much slower than the gateway heartbeat.
# Keep showing the last online pressure until this hold expires.
NODE_HOLD_MS = int(os.getenv("FIREBASE_NODE_HOLD_MS", str(2 * 60 * 60 * 1000)))
POLL_SECONDS = float(os.getenv("FIREBASE_POLL_SECONDS", "3"))
_NODE_KEY_RE = re.compile(r"^node(\d+)$", re.IGNORECASE)

_stop = threading.Event()
_thread: Optional[threading.Thread] = None


def firebase_enabled() -> bool:
    flag = os.getenv("FIREBASE_ENABLED", "true").lower().strip()
    if flag in ("0", "false", "no", "off"):
        return False
    return bool(os.getenv("FIREBASE_RTDB_URL", DEFAULT_RTDB_URL).strip())


def _rtdb_url() -> str:
    return os.getenv("FIREBASE_RTDB_URL", DEFAULT_RTDB_URL).rstrip("/")


def _api_key() -> str:
    return os.getenv("FIREBASE_WEB_API_KEY", DEFAULT_API_KEY).strip()


def _network_id_for_city(city: str) -> Optional[str]:
    raw = os.getenv("FIREBASE_CITY_MAP", DEFAULT_CITY_MAP)
    mapping: Dict[str, str] = {}
    for part in raw.split(","):
        if ":" not in part:
            continue
        city_key, net_id = part.split(":", 1)
        mapping[city_key.strip().lower()] = net_id.strip()
    return mapping.get((city or "").strip().lower())


def city_uses_firebase(city: str) -> bool:
    return firebase_enabled() and _network_id_for_city(city) is not None


def _explicit_node_map() -> Dict[str, str]:
    raw = os.getenv("FIREBASE_NODE_MAP", DEFAULT_NODE_MAP)
    out: Dict[str, str] = {}
    for part in raw.split(","):
        if ":" not in part:
            continue
        firebase_id, junction = part.split(":", 1)
        out[firebase_id.strip().lower()] = junction.strip().upper()
    return out


def firebase_id_to_junction(firebase_id: str) -> str:
    mapped = _explicit_node_map().get(firebase_id.strip().lower())
    if mapped:
        return mapped
    match = _NODE_KEY_RE.match(firebase_id.strip())
    if match:
        return f"J{int(match.group(1))}"
    return firebase_id.strip().upper()


def junction_to_firebase_id(junction_id: str) -> Optional[str]:
    wanted = (junction_id or "").strip().upper()
    for firebase_id, junction in _explicit_node_map().items():
        if junction == wanted:
            return firebase_id
    match = re.match(r"^J(\d+)$", wanted, re.IGNORECASE)
    if match:
        return f"node{int(match.group(1))}"
    return None


def _now_ms() -> int:
    return int(time.time() * 1000)


def _age_ms(ts_ms: Optional[int]) -> Optional[int]:
    if not ts_ms:
        return None
    return _now_ms() - int(ts_ms)


def reading_is_fresh(ts_ms: Optional[int], gateway_ok: bool) -> bool:
    """Gateway heartbeat / recently sampled node (3 minutes)."""
    age = _age_ms(ts_ms)
    if not gateway_ok or age is None or age < -60_000:
        return False
    return age <= STALE_MS


def reading_is_held(ts_ms: Optional[int], online_flag: bool, gateway_ok: bool) -> bool:
    """
    Show the last online pressure while the gateway is still heartbeating.
    Node sample time may be tens of minutes old; that is still the live value.
    """
    if not online_flag or not gateway_ok:
        return False
    age = _age_ms(ts_ms)
    if age is None or age < -60_000:
        return False
    return age <= NODE_HOLD_MS


@dataclass
class LiveNodeReading:
    firebase_id: str
    node_id: str
    pressure: float
    online_flag: bool
    timestamp_ms: int
    voltage: Optional[float] = None
    cfg_ok: Optional[bool] = None
    fault: Optional[int] = None
    gateway_online: bool = False
    display_online: bool = False
    fresh: bool = False
    usable: bool = False

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        if self.timestamp_ms:
            d["last_seen"] = datetime.fromtimestamp(
                self.timestamp_ms / 1000.0, tz=timezone.utc
            ).isoformat()
        else:
            d["last_seen"] = None
        d["is_live"] = self.display_online
        return d


class FirebaseRTDBClient:
    """Thread-safe REST poller for MECITECH live pressure nodes."""

    def __init__(self):
        self._lock = threading.Lock()
        self._http_lock = threading.Lock()
        self._client = httpx.Client(timeout=httpx.Timeout(8.0, connect=5.0))
        self._id_token: Optional[str] = None
        self._token_expires_at: float = 0.0
        self._refresh_token: Optional[str] = None
        self.gateway: Dict[str, Any] = {}
        self.nodes: Dict[str, LiveNodeReading] = {}
        self.last_error: Optional[str] = None
        self.last_refresh: float = 0.0
        self.network_id: str = os.getenv("FIREBASE_NETWORK_ID", DEFAULT_NETWORK_ID)
        self.total_polls = 0

    def _auth_params(self) -> Dict[str, str]:
        token = self._ensure_id_token()
        return {"auth": token} if token else {}

    def _ensure_id_token(self) -> Optional[str]:
        email = os.getenv("FIREBASE_AUTH_EMAIL", "").strip()
        password = os.getenv("FIREBASE_AUTH_PASSWORD", "").strip()
        if not email or not password:
            return None
        now = time.time()
        if self._id_token and now < self._token_expires_at - 60:
            return self._id_token
        key = _api_key()
        try:
            if self._refresh_token:
                resp = self._client.post(
                    f"https://securetoken.googleapis.com/v1/token?key={key}",
                    data={
                        "grant_type": "refresh_token",
                        "refresh_token": self._refresh_token,
                    },
                )
                resp.raise_for_status()
                payload = resp.json()
                self._id_token = payload.get("id_token")
                expires = float(payload.get("expires_in") or 3600)
                self._token_expires_at = now + expires
                self._refresh_token = payload.get("refresh_token") or self._refresh_token
                return self._id_token
            resp = self._client.post(
                f"https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?key={key}",
                json={
                    "email": email,
                    "password": password,
                    "returnSecureToken": True,
                },
            )
            resp.raise_for_status()
            payload = resp.json()
            self._id_token = payload.get("idToken")
            expires = float(payload.get("expiresIn") or 3600)
            self._token_expires_at = now + expires
            self._refresh_token = payload.get("refreshToken")
            return self._id_token
        except Exception as exc:
            logger.warning(f"Firebase Auth sign-in failed: {exc}")
            self.last_error = f"auth: {exc}"
            return None

    def _get_json(self, path: str, params: Optional[Dict[str, str]] = None) -> Any:
        url = f"{_rtdb_url()}{path}"
        query = dict(self._auth_params())
        if params:
            query.update(params)
        with self._http_lock:
            resp = self._client.get(url, params=query)
            resp.raise_for_status()
            if not resp.content:
                return None
            return resp.json()

    def refresh(self, force: bool = False) -> None:
        if not firebase_enabled():
            return
        now = time.time()
        with self._lock:
            if not force and self.last_refresh and (now - self.last_refresh) < 1.2:
                return
        network_id = os.getenv("FIREBASE_NETWORK_ID", DEFAULT_NETWORK_ID)
        try:
            gateway = self._get_json(f"/network/{network_id}/gateway.json") or {}
            if not isinstance(gateway, dict):
                gateway = {}
            gateway_online_flag = bool(gateway.get("online"))
            gateway_fresh = reading_is_fresh(gateway.get("lastSeen"), True)
            gateway_ok = gateway_online_flag and gateway_fresh

            shallow = self._get_json(
                f"/network/{network_id}/nodes.json",
                params={"shallow": "true"},
            ) or {}
            firebase_ids = [
                key for key, present in (shallow.items() if isinstance(shallow, dict) else [])
                if present and str(key).lower().startswith("node")
            ]
            if not firebase_ids:
                firebase_ids = list(_explicit_node_map().keys()) or ["node1", "node2"]

            readings: Dict[str, LiveNodeReading] = {}
            for firebase_id in firebase_ids:
                live = self._get_json(
                    f"/network/{network_id}/nodes/{firebase_id}/live.json"
                ) or {}
                if not isinstance(live, dict):
                    continue
                ts_ms = int(live.get("t") or 0)
                online_flag = bool(live.get("online"))
                fault_raw = live.get("fault")
                fault = int(fault_raw) if fault_raw not in (None, "", False) else None
                fresh = reading_is_fresh(ts_ms, gateway_ok)
                display_online = reading_is_held(ts_ms, online_flag, gateway_ok)
                usable = display_online and not fault
                raw_p = live.get("p")
                pressure = float(raw_p) if raw_p is not None else 0.0
                voltage = live.get("v")
                reading = LiveNodeReading(
                    firebase_id=firebase_id,
                    node_id=firebase_id_to_junction(firebase_id),
                    pressure=pressure,
                    online_flag=online_flag,
                    timestamp_ms=ts_ms,
                    voltage=float(voltage) if voltage is not None else None,
                    cfg_ok=bool(live.get("cfgOk")) if live.get("cfgOk") is not None else None,
                    fault=fault,
                    gateway_online=gateway_ok,
                    display_online=display_online,
                    fresh=fresh,
                    usable=usable,
                )
                readings[reading.node_id] = reading

            with self._lock:
                self.network_id = network_id
                self.gateway = {
                    "online": gateway_ok,
                    "raw_online": gateway_online_flag,
                    "lastSeen": gateway.get("lastSeen"),
                    "outbox": gateway.get("outbox", 0),
                    "fresh": gateway_fresh,
                }
                self.nodes = readings
                self.last_error = None
                self.last_refresh = time.time()
                self.total_polls += 1
        except Exception as exc:
            logger.warning(f"Firebase RTDB refresh failed: {exc}")
            with self._lock:
                self.last_error = str(exc)
                self.last_refresh = time.time()
                if self.gateway:
                    self.gateway["online"] = False
                for reading in self.nodes.values():
                    reading.gateway_online = False
                    reading.display_online = False
                    reading.usable = False

    def snapshot(self) -> Tuple[Dict[str, Any], Dict[str, LiveNodeReading]]:
        with self._lock:
            return dict(self.gateway), dict(self.nodes)

    def list_nodes(self) -> List[LiveNodeReading]:
        with self._lock:
            return list(self.nodes.values())

    def get_node(self, node_id: str) -> Optional[LiveNodeReading]:
        node_id = (node_id or "").upper()
        with self._lock:
            return self.nodes.get(node_id)

    def fetch_day_history(self, firebase_id: str, day: str) -> Any:
        network_id = os.getenv("FIREBASE_NETWORK_ID", DEFAULT_NETWORK_ID)
        return self._get_json(f"/network/{network_id}/nodes/{firebase_id}/{day}.json")

    def status(self) -> Dict[str, Any]:
        with self._lock:
            live = [n for n in self.nodes.values() if n.display_online]
            return {
                "enabled": firebase_enabled(),
                "source": "firebase-rtdb",
                "url": _rtdb_url(),
                "network_id": self.network_id,
                "gateway": dict(self.gateway),
                "live_nodes": len(live),
                "registered_nodes": len(self.nodes),
                "total_polls": self.total_polls,
                "last_error": self.last_error,
                "last_refresh": self.last_refresh,
                "stale_threshold_ms": STALE_MS,
                "live_node_ids": [n.node_id for n in live],
            }


client = FirebaseRTDBClient()


def start_firebase_poller() -> bool:
    global _thread
    if not firebase_enabled():
        logger.info("Firebase RTDB ingest disabled")
        return False
    if _thread and _thread.is_alive():
        return True
    _stop.clear()

    def _loop():
        logger.info(
            f"Firebase RTDB poller started ({_rtdb_url()} /network/"
            f"{os.getenv('FIREBASE_NETWORK_ID', DEFAULT_NETWORK_ID)})"
        )
        while not _stop.is_set():
            try:
                client.refresh(force=True)
            except Exception as exc:
                logger.warning(f"Firebase poller tick failed: {exc}")
            _stop.wait(POLL_SECONDS)
        logger.info("Firebase RTDB poller stopped")

    _thread = threading.Thread(target=_loop, name="firebase-rtdb", daemon=True)
    _thread.start()
    return True


def stop_firebase_poller() -> None:
    _stop.set()
    global _thread
    if _thread and _thread.is_alive():
        _thread.join(timeout=4)
    _thread = None
    try:
        client._client.close()
    except Exception:
        pass
