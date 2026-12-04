"""
Build operator snapshots from live Firebase pressure — never from EPANET solves.
"""

from __future__ import annotations

import statistics
import time
from collections import defaultdict, deque
from typing import Any, DefaultDict, Deque, Dict, Optional

from backend.epanet.geodata import map_center
from backend.epanet.simulator import NetworkSnapshot, NodeState, PipeState
from backend.iot.firebase_rtdb import (
    city_uses_firebase,
    client as firebase_client,
    firebase_enabled,
)
from backend.iot.telemetry import registry as iot_registry

_pressure_windows: DefaultDict[str, Deque[float]] = defaultdict(lambda: deque(maxlen=40))
_BASELINE_MIN_SAMPLES = 12


def get_display_snapshot(simulator) -> Dict[str, Any]:
    """
    Snapshot shown on the dashboard, government portal, and REST.

    When Firebase is enabled, EPANET is used only as topology (names,
    coordinates, pipe geometry). Pressures, flows, demand, and leak
    scenarios are not simulated.
    """
    if firebase_enabled():
        firebase_client.refresh()
        if city_uses_firebase(getattr(simulator, "city", "")):
            return _firebase_snapshot(simulator)
        return _offline_topology_snapshot(simulator, reason="no-firebase-network")

    snap = simulator.run_simulation()
    return iot_registry.apply_to_snapshot(simulator.to_json(snap))


def _node_meta(simulator, node_id: str) -> Dict[str, Any]:
    meta = dict(simulator.network_def.NODES.get(node_id) or {})
    if simulator.wn is not None:
        try:
            wn_node = simulator.wn.get_node(node_id)
            meta["elev"] = wn_node.elevation
            if wn_node.coordinates:
                meta["x"], meta["y"] = wn_node.coordinates
        except Exception:
            pass
    return meta


def _firebase_snapshot(simulator) -> Dict[str, Any]:
    gateway, readings = firebase_client.snapshot()
    geodata = getattr(simulator, "_geodata", {}) or {}

    nodes = []
    sensor_count = 0
    online_count = 0
    warning_count = 0

    for node_id, meta in simulator.network_def.NODES.items():
        live_meta = _node_meta(simulator, node_id)
        latlng = geodata.get(node_id)
        reading = readings.get(node_id)
        has_sensor = reading is not None
        if has_sensor:
            sensor_count += 1

        if reading and reading.display_online:
            online_count += 1
            pressure = reading.pressure
            baseline_key = f"{simulator.city}:{node_id}"
            if reading.usable:
                _pressure_windows[baseline_key].append(pressure)
            samples = list(_pressure_windows[baseline_key])
            if len(samples) >= _BASELINE_MIN_SAMPLES:
                baseline = float(statistics.median(samples))
                drop = max(0.0, baseline - pressure) if reading.usable else 0.0
            else:
                baseline = pressure
                drop = 0.0
            if reading.fault:
                status = "warning"
                warning_count += 1
            elif drop > 0.05:
                status = "warning"
                warning_count += 1
            else:
                status = "normal"
            is_anomaly = bool(reading.usable and drop > 0.05)
            online = True
            elev = live_meta.get("elev", meta["elev"])
            head = round(elev + pressure * 10.197, 2)
        else:
            pressure = 0.0
            samples = list(_pressure_windows.get(f"{simulator.city}:{node_id}", []))
            baseline = float(statistics.median(samples)) if samples else 0.0
            drop = 0.0
            status = "offline"
            is_anomaly = False
            online = False
            head = round(live_meta.get("elev", meta["elev"]), 2)

        nodes.append(NodeState(
            id=node_id,
            name=meta["name"],
            pressure=round(pressure, 4),
            head=head,
            demand=0.0,
            elevation=round(live_meta.get("elev", meta["elev"]), 2),
            x=live_meta.get("x", meta["x"]),
            y=live_meta.get("y", meta["y"]),
            status=status,
            is_anomaly=is_anomaly,
            pressure_baseline=round(baseline, 4),
            pressure_drop=round(drop, 4),
            lat=latlng[0] if latlng else None,
            lng=latlng[1] if latlng else None,
            has_sensor=has_sensor,
            online=online,
            firebase_id=reading.firebase_id if reading else None,
            fault=reading.fault if reading else None,
            cfg_ok=reading.cfg_ok if reading else None,
            voltage=reading.voltage if reading else None,
            live_at=(reading.timestamp_ms / 1000.0) if reading and reading.timestamp_ms else None,
        ))

    nodes_by_id = {n.id: n for n in nodes}
    pipes = []
    for pipe_id, meta in simulator.network_def.PIPES.items():
        start = nodes_by_id.get(meta["from"])
        end = nodes_by_id.get(meta["to"])
        statuses = [s.status for s in (start, end) if s]
        if "leak" in statuses or "burst" in statuses:
            pipe_status = "leak"
        elif "warning" in statuses:
            pipe_status = "warning"
        else:
            pipe_status = "normal"
        pipes.append(PipeState(
            id=pipe_id,
            start_node=meta["from"],
            end_node=meta["to"],
            flow=0.0,
            velocity=0.0,
            headloss=0.0,
            length=meta["length"],
            diameter=meta["diameter"] * 1000,
            status=pipe_status,
        ))

    health = 100.0
    if sensor_count:
        health = max(0.0, 100.0 * (online_count / sensor_count) - warning_count * 8)

    snap = NetworkSnapshot(
        timestamp=time.time(),
        scenario="normal",
        nodes=nodes,
        pipes=pipes,
        total_demand=0.0,
        total_leakage=0.0,
        system_health=round(min(100.0, health), 1),
        simulation_time=time.time(),
        engine="firebase",
        city=simulator.city,
        city_label=simulator.network_def.TITLE.title() if hasattr(simulator.network_def, "TITLE") else simulator.city,
        title=simulator.network_def.TITLE,
        infrastructure=_infrastructure(simulator),
        map_center=_map_center(simulator),
    )
    # Prefer the NETWORKS label when available
    try:
        from backend.epanet.simulator import NETWORKS
        snap.city_label = NETWORKS[simulator.city]["label"]
    except Exception:
        pass

    payload = simulator.to_json(snap)
    payload.pop("ground_truth", None)
    payload["engine"] = "firebase"
    payload["iot_mode"] = "live"
    payload["iot_live_nodes"] = [n.node_id for n in readings.values() if n.display_online]
    payload["gateway"] = gateway
    payload["data_source"] = "firebase-rtdb"
    return payload


def _offline_topology_snapshot(simulator, reason: str) -> Dict[str, Any]:
    geodata = getattr(simulator, "_geodata", {}) or {}
    nodes = []
    for node_id, meta in simulator.network_def.NODES.items():
        live_meta = _node_meta(simulator, node_id)
        latlng = geodata.get(node_id)
        nodes.append(NodeState(
            id=node_id,
            name=meta["name"],
            pressure=0.0,
            head=round(live_meta.get("elev", meta["elev"]), 2),
            demand=0.0,
            elevation=round(live_meta.get("elev", meta["elev"]), 2),
            x=live_meta.get("x", meta["x"]),
            y=live_meta.get("y", meta["y"]),
            status="offline",
            is_anomaly=False,
            pressure_baseline=0.0,
            pressure_drop=0.0,
            lat=latlng[0] if latlng else None,
            lng=latlng[1] if latlng else None,
            has_sensor=False,
            online=False,
        ))
    pipes = [
        PipeState(
            id=pipe_id,
            start_node=meta["from"],
            end_node=meta["to"],
            flow=0.0,
            velocity=0.0,
            headloss=0.0,
            length=meta["length"],
            diameter=meta["diameter"] * 1000,
            status="normal",
        )
        for pipe_id, meta in simulator.network_def.PIPES.items()
    ]
    snap = NetworkSnapshot(
        timestamp=time.time(),
        scenario="normal",
        nodes=nodes,
        pipes=pipes,
        total_demand=0.0,
        total_leakage=0.0,
        system_health=0.0,
        simulation_time=time.time(),
        engine="firebase",
        city=simulator.city,
        city_label=simulator.city,
        title=simulator.network_def.TITLE,
        infrastructure=_infrastructure(simulator),
        map_center=_map_center(simulator),
    )
    try:
        from backend.epanet.simulator import NETWORKS
        snap.city_label = NETWORKS[simulator.city]["label"]
    except Exception:
        pass
    payload = simulator.to_json(snap)
    payload.pop("ground_truth", None)
    payload["engine"] = "firebase"
    payload["iot_mode"] = "offline"
    payload["iot_live_nodes"] = []
    payload["data_source"] = "firebase-rtdb"
    payload["offline_reason"] = reason
    return payload


def _infrastructure(simulator):
    geodata = getattr(simulator, "_geodata", {}) or {}
    rows = []
    for item in simulator.network_def.INFRASTRUCTURE:
        row = dict(item)
        pt = geodata.get(row["id"])
        if pt:
            row["lat"], row["lng"] = pt
        rows.append(row)
    return rows


def _map_center(simulator) -> Optional[Dict[str, float]]:
    center = map_center(getattr(simulator, "_geodata", {}) or {})
    if not center:
        return None
    return {"lat": center[0], "lng": center[1]}
