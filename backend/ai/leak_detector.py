"""
Leak Detection Engine for Maayan.

Detects leaks from how EPANET pressures change across the live network:
  - drop vs the EPANET baseline solve (no leak)
  - temporal slope at each junction (dP/dt)
  - spatial coherence: connected nodes declining together
    (hydraulic signature of a leak, not a city-wide demand swing)

Isolation Forest + gradient boosting score the 12-node pressure field;
a Random Forest locator estimates the origin junction. Simulator
ground-truth is used only for training labels, never to force an alert.
"""

from __future__ import annotations

import os
import threading
from collections import defaultdict
from typing import List, Dict, Optional, Any, Set
from dataclasses import dataclass, asdict
from datetime import datetime

import joblib
import numpy as np
from loguru import logger
from sklearn.ensemble import IsolationForest, RandomForestRegressor, GradientBoostingClassifier
from sklearn.preprocessing import StandardScaler

from backend.ai.model_trainer import (
    NODE_FEATURES,
    MODEL_DIR,
    ISO_MODEL_FILE,
    RF_LOCATION_FILE,
    GB_SEVERITY_FILE,
    SCALER_FILE,
    train_models,
    save_models,
    load_metrics,
)
from backend.ai.learning_store import LearningStore
from backend.ai.continuous_learner import ContinuousLearner
from backend.epanet.geodata import resolve_leak_coordinates


@dataclass
class LeakReport:
    """Structured leak detection result."""
    detected: bool
    location: str
    node_id: Optional[str]
    pipe_id: Optional[str]
    probability: float
    severity: str
    pressure_drop: float
    estimated_flow_loss: float
    affected_nodes: List[str]
    confidence: float
    detection_method: str
    timestamp: str
    alert_level: str
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    geo_source: str = "epanet-inp-geodata"
    trend_slope: float = 0.0
    spatial_coherence: float = 0.0


def _pipe_adjacency(pipes: List[Dict]) -> Dict[str, Set[str]]:
    adj: Dict[str, Set[str]] = defaultdict(set)
    for pipe in pipes or []:
        a = pipe.get("start_node")
        b = pipe.get("end_node")
        if not a or not b:
            continue
        adj[a].add(b)
        adj[b].add(a)
    return adj


def _slope(history: List[float], window: int = 8) -> float:
    """bar per tick. Negative = pressure falling."""
    if len(history) < 4:
        return 0.0
    y = np.array(history[-window:], dtype=float)
    x = np.arange(len(y), dtype=float)
    return float(np.polyfit(x, y, 1)[0])


class StatisticalDetector:
    """
    Leak detector from EPANET pressure tendencies across nodes.

    A leak is a *localized* falling cluster, not a uniform demand-pattern
    dip. We require either a sustained drop vs the EPANET baseline, or a
    negative slope that also appears on graph neighbors.
    """

    THRESHOLDS = {
        "none":   0.015,
        "low":    0.020,
        "medium": 0.050,
        "high":   0.150,
        "burst":  0.250,
    }
    SLOPE_FALLING = -0.0015  # bar / tick (~2s)
    LOCALIZATION_RATIO = 1.45

    def __init__(self):
        self.pressure_history: Dict[str, List[float]] = {}
        self.drop_history: Dict[str, List[float]] = {}
        self.window_size = 30

    def update(self, node_id: str, pressure: float, drop: float):
        self.pressure_history.setdefault(node_id, []).append(pressure)
        self.drop_history.setdefault(node_id, []).append(drop)
        cap = self.window_size * 3
        if len(self.pressure_history[node_id]) > cap:
            self.pressure_history[node_id] = self.pressure_history[node_id][-cap:]
        if len(self.drop_history[node_id]) > cap:
            self.drop_history[node_id] = self.drop_history[node_id][-cap:]

    def detect(self, nodes: List[Dict], pipes: Optional[List[Dict]] = None) -> Dict[str, Any]:
        adj = _pipe_adjacency(pipes or [])
        scores: Dict[str, float] = {}
        slopes: Dict[str, float] = {}
        drops: Dict[str, float] = {}
        anomalies = []

        for node in nodes:
            node_id = node["id"]
            pressure = float(node["pressure"])
            baseline = float(node.get("pressure_baseline") or pressure)
            drop = float(node.get("pressure_drop") or max(0.0, baseline - pressure))
            self.update(node_id, pressure, drop)
            drops[node_id] = drop
            slopes[node_id] = _slope(self.pressure_history[node_id])

            if drop > self.THRESHOLDS["none"] or slopes[node_id] <= self.SLOPE_FALLING:
                anomalies.append({
                    "node_id": node_id,
                    "pressure_drop": drop,
                    "pressure": pressure,
                    "baseline": baseline,
                    "slope": slopes[node_id],
                })

        if not drops:
            return {
                "detected": False, "drop": 0.0, "node": None, "anomalies": [],
                "slope": 0.0, "spatial_coherence": 0.0, "method": "pressure-tendency",
            }

        drop_values = np.array(list(drops.values()), dtype=float)
        median_drop = float(np.median(drop_values))
        max_drop = float(np.max(drop_values))
        localization = max_drop / max(median_drop, 0.005)

        for node in nodes:
            nid = node["id"]
            neighbors = [n for n in adj.get(nid, set()) if n in drops]
            neighbor_drops = [drops[n] for n in neighbors] or [0.0]
            neighbor_slopes = [slopes.get(n, 0.0) for n in neighbors] or [0.0]
            falling_neighbors = sum(
                1 for d, s in zip(neighbor_drops, neighbor_slopes)
                if d > self.THRESHOLDS["none"] or s <= self.SLOPE_FALLING
            )
            coherence = falling_neighbors / max(len(neighbors), 1)

            # Localized EPANET drop + falling trend + neighbors moving with it
            slope_term = max(0.0, -slopes[nid] * 40.0)
            scores[nid] = (
                drops[nid] * 4.0
                + slope_term
                + coherence * 0.08
                + max(0.0, drops[nid] - median_drop) * 2.0
            )

        worst_node = max(scores, key=scores.get)
        worst_drop = drops[worst_node]
        worst_slope = slopes[worst_node]
        neighbors = [n for n in adj.get(worst_node, set()) if n in drops]
        falling_neighbors = [
            n for n in neighbors
            if drops[n] > self.THRESHOLDS["none"] or slopes.get(n, 0.0) <= self.SLOPE_FALLING
        ]
        spatial_coherence = len(falling_neighbors) / max(len(neighbors), 1)

        sustained = worst_drop >= self.THRESHOLDS["low"]
        emerging = (
            worst_slope <= self.SLOPE_FALLING
            and worst_drop >= self.THRESHOLDS["none"]
            and spatial_coherence >= 0.25
        )
        clustered = (
            localization >= self.LOCALIZATION_RATIO
            and worst_drop >= self.THRESHOLDS["none"]
            and len(falling_neighbors) >= 1
        )
        # Uniform city-wide dip (demand pattern) is not a leak
        uniform_demand = localization < 1.2 and worst_drop < self.THRESHOLDS["medium"]

        detected = (sustained or emerging or clustered) and not uniform_demand

        return {
            "detected": bool(detected),
            "drop": worst_drop,
            "node": worst_node if detected else None,
            "anomalies": anomalies,
            "slope": worst_slope,
            "spatial_coherence": round(spatial_coherence, 3),
            "localization_ratio": round(localization, 3),
            "method": "pressure-tendency",
            "scores": scores,
            "slopes": {k: float(v) for k, v in slopes.items()},
            "drops": {k: float(v) for k, v in drops.items()},
        }

    def classify_severity(self, pressure_drop: float) -> str:
        if pressure_drop >= self.THRESHOLDS["burst"]:
            return "burst"
        elif pressure_drop >= self.THRESHOLDS["high"]:
            return "high"
        elif pressure_drop >= self.THRESHOLDS["medium"]:
            return "medium"
        elif pressure_drop >= self.THRESHOLDS["low"]:
            return "low"
        return "none"


class MLLeakDetector:
    """Machine learning leak detector with hot-reload support."""

    FEATURES = NODE_FEATURES

    def __init__(self):
        self.iso_forest: Optional[IsolationForest] = None
        self.rf_locator: Optional[RandomForestRegressor] = None
        self.gb_severity: Optional[GradientBoostingClassifier] = None
        self.scaler: Optional[StandardScaler] = None
        self.is_trained = False
        self._model_lock = threading.Lock()
        self._load_or_train()

    def _load_or_train(self):
        os.makedirs(MODEL_DIR, exist_ok=True)
        iso_path = os.path.join(MODEL_DIR, ISO_MODEL_FILE)
        scaler_path = os.path.join(MODEL_DIR, SCALER_FILE)

        if os.path.exists(iso_path) and os.path.exists(scaler_path):
            try:
                with self._model_lock:
                    self.iso_forest = joblib.load(iso_path)
                    self.scaler = joblib.load(scaler_path)
                    rf_path = os.path.join(MODEL_DIR, RF_LOCATION_FILE)
                    if os.path.exists(rf_path):
                        self.rf_locator = joblib.load(rf_path)
                    gb_path = os.path.join(MODEL_DIR, GB_SEVERITY_FILE)
                    if os.path.exists(gb_path):
                        self.gb_severity = joblib.load(gb_path)
                    self.is_trained = True
                logger.info("ML models loaded from disk")
                return
            except Exception as e:
                logger.warning(f"Model load failed: {e}")

        logger.info("Training ML models from EPANET-generated data...")
        self._train_initial()

    def _generate_training_data(self, n_samples: int = 600):
        from backend.epanet.simulator import EpanetSimulator

        sim = EpanetSimulator()
        use_real = sim.engine == "epanet"
        node_order = list(sim.network_def.NODES.keys())

        logger.info(
            f"Generating {n_samples} training samples using "
            f"{'REAL EPANET 2.2 solves' if use_real else 'calibrated synthetic approximation'}..."
        )

        leak_nodes = ["J7", "J3", "J5", "J6", "J8"] if use_real else ["J7"]
        severity_bins = [
            ("normal", 0.0, 0.0, 0),
            ("small",  0.5, 2.5, 1),
            ("medium", 2.5, 6.5, 2),
            ("burst",  8.0, 15.0, 3),
        ]
        bin_weights = [0.35, 0.20, 0.25, 0.20]

        X, y_loc, y_sev = [], [], []
        for i in range(n_samples):
            bin_idx = np.random.choice(len(severity_bins), p=bin_weights)
            label, lo, hi, sev_class = severity_bins[bin_idx]

            if label == "normal":
                leak_node, leak_demand = None, 0.0
            else:
                leak_node = str(np.random.choice(leak_nodes))
                leak_demand = float(np.random.uniform(lo, hi))

            if use_real:
                solved = sim._solve(leak_node, leak_demand)
                pressures = np.array([solved["pressure_bar"][nid] for nid in node_order])
            else:
                drops = sim._propagate_pressure_drop(leak_node, leak_demand)
                pressures = np.array([
                    sim.baseline_pressures[nid] - drops.get(nid, 0.0) + np.random.normal(0, 0.005)
                    for nid in node_order
                ])

            X.append(pressures)
            y_loc.append(node_order.index(leak_node) if leak_node else -1)
            y_sev.append(sev_class)

            if use_real and (i + 1) % 100 == 0:
                logger.info(f"  ...{i + 1}/{n_samples} real EPANET solves complete")

        return np.array(X), np.array(y_loc), np.array(y_sev)

    def _train_initial(self):
        try:
            X, y_loc, y_sev = self._generate_training_data(600)
            import pandas as pd
            df = pd.DataFrame(X, columns=NODE_FEATURES)
            df["leak_node_idx"] = y_loc
            df["label"] = y_sev
            df["leak_node"] = [
                NODE_FEATURES[i] if i >= 0 else "none" for i in y_loc
            ]
            df["scenario"] = [
                {0: "normal", 1: "small", 2: "medium", 3: "burst"}.get(s, "normal")
                for s in y_sev
            ]

            store = LearningStore()
            os.makedirs("data/training", exist_ok=True)
            df.to_csv("data/training/training_data_latest.csv", index=False)

            models, metrics = train_models(df)
            save_models(models, metrics)
            self.hot_reload(models)
            logger.info("Initial ML models trained and saved successfully")
        except Exception as e:
            logger.error(f"ML training failed: {e}")

    def hot_reload(self, models: Dict[str, Any]) -> None:
        """Swap in freshly trained models without restarting the server."""
        with self._model_lock:
            self.scaler = models["scaler"]
            self.iso_forest = models["iso_forest"]
            self.rf_locator = models.get("rf_locator")
            self.gb_severity = models["gb_severity"]
            self.is_trained = True
        logger.info("ML models hot-reloaded")

    def predict(self, node_pressures: Dict[str, float]) -> Dict[str, Any]:
        with self._model_lock:
            if not self.is_trained or self.scaler is None:
                return {"anomaly": False, "severity_class": 0, "confidence": 0.0, "located_node": None}

            feature_vector = np.array([
                node_pressures.get(nid, 3.0) for nid in self.FEATURES
            ]).reshape(1, -1)

            try:
                X_scaled = self.scaler.transform(feature_vector)
                iso_pred = self.iso_forest.predict(X_scaled)[0]
                anomaly_score = self.iso_forest.score_samples(X_scaled)[0]
                is_anomaly = iso_pred == -1

                severity_class = 0
                severity_proba = [1.0, 0.0, 0.0, 0.0]
                if self.gb_severity is not None:
                    severity_class = int(self.gb_severity.predict(X_scaled)[0])
                    severity_proba = self.gb_severity.predict_proba(X_scaled)[0].tolist()

                located_node = None
                if self.rf_locator is not None:
                    loc_raw = float(self.rf_locator.predict(X_scaled)[0])
                    loc_idx = int(np.clip(np.round(loc_raw), 0, len(self.FEATURES) - 1))
                    located_node = self.FEATURES[loc_idx]

                confidence = min(100, max(0, (abs(anomaly_score) + 0.5) * 60))

                return {
                    "anomaly": is_anomaly,
                    "anomaly_score": float(anomaly_score),
                    "severity_class": severity_class,
                    "severity_proba": severity_proba,
                    "confidence": round(confidence, 1),
                    "located_node": located_node,
                }
            except Exception as e:
                logger.error(f"ML prediction error: {e}")
                return {"anomaly": False, "severity_class": 0, "confidence": 0.0, "located_node": None}


class LeakDetectionEngine:
    """Main orchestrator combining statistical + ML detection."""

    SEVERITY_LABELS = ["none", "low", "medium", "high", "burst"]
    ALERT_COLORS = {
        "none": "green", "low": "yellow", "medium": "orange",
        "high": "red", "burst": "red",
    }
    NODE_TO_PIPE = {
        "J7": "P7", "J6": "P6", "J8": "P8", "J5": "P5", "J4": "P4",
        "J3": "P3", "J2": "P2", "J1": "P1",
    }

    def __init__(self):
        self.statistical = StatisticalDetector()
        self.ml = MLLeakDetector()
        self.learner = ContinuousLearner(self.ml)
        self.last_report: Optional[LeakReport] = None
        self.last_slopes: Dict[str, float] = {}

    def analyze(self, snapshot_dict: Dict) -> LeakReport:
        nodes = snapshot_dict.get("nodes", [])
        pipes = snapshot_dict.get("pipes", [])
        live_firebase = snapshot_dict.get("engine") == "firebase"

        if live_firebase:
            nodes = [
                n for n in nodes
                if n.get("has_sensor")
                and n.get("status") != "offline"
                and not n.get("fault")
            ]
            stat_result = self.statistical.detect(nodes, pipes)
            ml_result = {
                "anomaly": False,
                "severity_class": 0,
                "confidence": 0.0,
                "located_node": None,
            }
        else:
            stat_result = self.statistical.detect(nodes, pipes)
            pressures = {n["id"]: n["pressure"] for n in nodes}
            ml_result = self.ml.predict(pressures)

        zone_names = {n["id"]: n.get("name", n["id"]) for n in snapshot_dict.get("nodes", [])}
        report = self._combine(stat_result, ml_result, snapshot_dict, zone_names)
        self.last_report = report
        self.last_slopes = {
            k: float(v) for k, v in (stat_result.get("slopes") or {}).items()
        }

        if not live_firebase:
            self.learner.observe(snapshot_dict, self.to_dict(report))

        return report

    def _pipe_for_node(self, node_id: Optional[str], pipes: List[Dict], drops: Dict[str, float]) -> Optional[str]:
        if not node_id:
            return None
        best_pipe = None
        best_other_drop = -1.0
        for pipe in pipes or []:
            start = pipe.get("start_node")
            end = pipe.get("end_node")
            if node_id not in (start, end):
                continue
            other = end if start == node_id else start
            other_drop = drops.get(other, 0.0)
            if other_drop > best_other_drop:
                best_other_drop = other_drop
                best_pipe = pipe.get("id")
        return best_pipe or self.NODE_TO_PIPE.get(node_id)

    def _combine(
        self,
        stat: Dict,
        ml: Dict,
        snapshot_dict: Dict,
        zone_names: Optional[Dict[str, str]] = None,
    ) -> LeakReport:
        nodes = snapshot_dict.get("nodes", [])
        pipes = snapshot_dict.get("pipes", [])
        drops = {n["id"]: float(n.get("pressure_drop") or 0.0) for n in nodes}

        tendency_hit = bool(stat.get("detected"))
        max_drop = float(stat.get("drop") or 0.0)
        localization = float(stat.get("localization_ratio") or 0.0)
        slope = float(stat.get("slope") or 0.0)
        # Isolation Forest scores the 12-node field but cannot raise an alert
        # without hydraulic evidence: a localized drop or a falling trend.
        hydraulic_signal = (
            (max_drop >= self.statistical.THRESHOLDS["none"] and localization >= 1.15)
            or slope <= self.statistical.SLOPE_FALLING
        )
        ml_hit = bool(ml.get("anomaly")) and hydraulic_signal
        detected = tendency_hit or ml_hit

        worst_node = stat.get("node")
        ml_node = ml.get("located_node")
        if detected and not worst_node and ml_node:
            worst_node = ml_node
        elif detected and ml_node and ml_node in drops and worst_node in drops:
            # Prefer the junction the pressure field + locator agree on
            if drops[ml_node] >= drops[worst_node] * 0.7:
                worst_node = ml_node

        anomalies = stat.get("anomalies", [])
        spatial_coherence = float(stat.get("spatial_coherence") or 0.0)

        stat_severity = self.statistical.classify_severity(max_drop)
        ml_severity_idx = ml.get("severity_class", 0)
        ml_severity = self.SEVERITY_LABELS[min(ml_severity_idx, 4)]

        severity_priority = {"none": 0, "low": 1, "medium": 2, "high": 3, "burst": 4}
        if ml_hit and severity_priority.get(ml_severity, 0) > severity_priority.get(stat_severity, 0):
            severity = ml_severity
        else:
            severity = stat_severity

        if not detected:
            severity = "none"

        REAL_BURST_REFERENCE_BAR = 0.32
        stat_prob = min(100, (max_drop / REAL_BURST_REFERENCE_BAR) * 100) if detected else 0
        ml_conf = ml.get("confidence", 0.0) if ml_hit else 0
        spatial_boost = min(25.0, spatial_coherence * 25.0) if detected else 0
        probability = round(min(100.0, stat_prob * 0.5 + ml_conf * 0.35 + spatial_boost), 1)

        zone_names = zone_names or {}
        pipe_id = self._pipe_for_node(worst_node, pipes, drops) if detected else None
        location = "No anomaly detected"
        if detected and worst_node:
            zone = zone_names.get(worst_node, worst_node)
            if pipe_id:
                location = (
                    f"{zone} ({worst_node}) on EPANET pipe {pipe_id} "
                    f"— localized pressure fall ({spatial_coherence:.0%} neighbor coherence)"
                )
            else:
                location = f"EPANET junction {zone} ({worst_node})"

        flow_loss = round(max(0.0, 34.4 * max_drop + 1.0), 2) if detected else 0.0
        affected = [
            a["node_id"] for a in anomalies
            if a.get("pressure_drop", 0) > self.statistical.THRESHOLDS["none"]
        ]

        methods = []
        if tendency_hit:
            methods.append("pressure-tendency")
        if ml_hit:
            methods.append("ml-field")
        detection_method = "+".join(methods) if methods else "none"

        geo = {}
        for n in nodes:
            if n.get("lat") is not None and n.get("lng") is not None:
                geo[n["id"]] = (float(n["lat"]), float(n["lng"]))
        for item in snapshot_dict.get("infrastructure") or []:
            if item.get("lat") is not None and item.get("lng") is not None:
                geo[item["id"]] = (float(item["lat"]), float(item["lng"]))

        lat, lng, geo_source = resolve_leak_coordinates(
            geo, worst_node if detected else None, pipe_id if detected else None, pipes
        )

        return LeakReport(
            detected=detected,
            location=location,
            node_id=worst_node if detected else None,
            pipe_id=pipe_id if detected else None,
            probability=probability,
            severity=severity if detected else "none",
            pressure_drop=round(max_drop, 3),
            estimated_flow_loss=flow_loss if detected else 0.0,
            affected_nodes=affected,
            confidence=round(float(ml.get("confidence") or 0.0), 1),
            detection_method=detection_method,
            timestamp=datetime.utcnow().isoformat(),
            alert_level=self.ALERT_COLORS.get(severity if detected else "none", "green"),
            latitude=lat,
            longitude=lng,
            geo_source=geo_source,
            trend_slope=round(slope, 5),
            spatial_coherence=round(spatial_coherence, 3),
        )

    def to_dict(self, report: LeakReport) -> Dict:
        d = asdict(report)
        d["detected"] = bool(d["detected"])
        d["probability"] = float(d["probability"])
        d["pressure_drop"] = float(d["pressure_drop"])
        d["estimated_flow_loss"] = float(d["estimated_flow_loss"])
        d["confidence"] = float(d["confidence"])
        return d

    def learning_status(self) -> Dict[str, Any]:
        return self.learner.get_status()
