"""
observability_stack.py

Simulates the Prometheus + Grafana observability stack for Twilio's
cloud infrastructure. Demonstrates:
- Prometheus metrics collection and burn-rate calculation
- Multi-window SLO alerting (1h/6h/24h/72h)
- Grafana dashboard panel generation
- Automated rollback controller
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple
import math


@dataclass
class MetricSample:
    """A single Prometheus metric sample."""
    name: str
    value: float
    labels: Dict[str, str] = field(default_factory=dict)
    timestamp: float = 0.0


@dataclass
class PrometheusMetricsCollector:
    """Simulates Prometheus metrics collection and time-series storage."""
    metrics: Dict[str, List[MetricSample]] = field(default_factory=dict)
    scrape_interval_seconds: int = 15

    def register_metric(self, name: str) -> None:
        """Register a new metric family."""
        if name not in self.metrics:
            self.metrics[name] = []

    def record(self, name: str, value: float, labels: Optional[Dict] = None, timestamp: float = 0.0) -> None:
        """Record a metric sample."""
        if name not in self.metrics:
            self.register_metric(name)
        self.metrics[name].append(MetricSample(
            name=name,
            value=value,
            labels=labels or {},
            timestamp=timestamp,
        ))

    def get_latest(self, name: str) -> Optional[float]:
        """Get the most recent value for a metric."""
        samples = self.metrics.get(name, [])
        return samples[-1].value if samples else None

    def calculate_rate(self, name: str, window: int = 5) -> float:
        """Calculate per-second rate over last N samples."""
        samples = self.metrics.get(name, [])
        if len(samples) < 2:
            return 0.0
        window_samples = samples[-window:]
        if len(window_samples) < 2:
            return 0.0
        delta_value = window_samples[-1].value - window_samples[0].value
        delta_time = (len(window_samples) - 1) * self.scrape_interval_seconds
        return delta_value / delta_time if delta_time > 0 else 0.0

    def calculate_error_rate(self, total_metric: str, error_metric: str) -> float:
        """Calculate error rate as errors/total."""
        total = self.get_latest(total_metric) or 0.0
        errors = self.get_latest(error_metric) or 0.0
        if total == 0:
            return 0.0
        return errors / total

    def p99_latency(self, name: str) -> Optional[float]:
        """Approximate P99 from recorded samples."""
        samples = self.metrics.get(name, [])
        if not samples:
            return None
        values = sorted(s.value for s in samples)
        idx = math.ceil(0.99 * len(values)) - 1
        return values[max(idx, 0)]

    def metric_names(self) -> List[str]:
        return list(self.metrics.keys())


@dataclass
class SLOBurnRateAlertRule:
    """
    Multi-window SLO burn-rate alert rule.
    Follows Google SRE alerting on burn rates pattern.
    """
    slo_name: str
    error_budget_percentage: float  # e.g. 0.001 for 99.9% SLO
    windows: List[Tuple[str, float, float]] = field(default_factory=list)
    # Each tuple: (window_label, hours, burn_rate_threshold)

    def __post_init__(self):
        if not self.windows:
            # Standard multi-window: fast burn (1h/5h) + slow burn (6h/30h)
            self.windows = [
                ("1h", 1.0, 14.4),
                ("6h", 6.0, 6.0),
                ("24h", 24.0, 3.0),
                ("72h", 72.0, 1.0),
            ]

    def calculate_burn_rate(self, window_hours: float, observed_error_rate: float) -> float:
        """Calculate burn rate: how fast error budget is consumed."""
        return observed_error_rate / self.error_budget_percentage

    def evaluate(self, observed_error_rates: Dict[str, float]) -> List[Dict]:
        """Evaluate all windows and return firing alerts."""
        firing = []
        for window_label, window_hours, threshold in self.windows:
            rate = observed_error_rates.get(window_label, 0.0)
            burn_rate = self.calculate_burn_rate(window_hours, rate)
            if burn_rate >= threshold:
                firing.append({
                    "slo": self.slo_name,
                    "window": window_label,
                    "burn_rate": round(burn_rate, 2),
                    "threshold": threshold,
                    "action": "page" if window_label in ("1h", "6h") else "ticket",
                })
        return firing

    def time_to_exhaustion_hours(self, burn_rate: float) -> float:
        """Estimate hours until error budget is fully consumed."""
        if burn_rate <= 0:
            return float("inf")
        # Hours in the SLO period (assume 30 days = 720 hours)
        slo_period_hours = 720.0
        return slo_period_hours / burn_rate

    def is_budget_safe(self, observed_error_rate: float) -> bool:
        """Return True if error rate is within budget for all windows."""
        rates = {w[0]: observed_error_rate for w in self.windows}
        return len(self.evaluate(rates)) == 0


@dataclass
class GrafanaDashboard:
    """Simulates Grafana dashboard panel generation."""
    dashboard_name: str
    panels: List[Dict] = field(default_factory=list)

    def add_panel(self, title: str, panel_type: str, query: str, thresholds: Optional[List[float]] = None) -> Dict:
        """Add a dashboard panel."""
        panel = {
            "id": len(self.panels) + 1,
            "title": title,
            "type": panel_type,
            "query": query,
            "thresholds": thresholds or [],
        }
        self.panels.append(panel)
        return panel

    def add_error_rate_panel(self, service: str) -> Dict:
        return self.add_panel(
            title=f"{service} Error Rate",
            panel_type="graph",
            query=f'rate(http_requests_total{{service="{service}",status=~"5.."}}[5m]) / rate(http_requests_total{{service="{service}"}}[5m])',
            thresholds=[0.01, 0.05],
        )

    def add_latency_panel(self, service: str, percentile: str = "99") -> Dict:
        return self.add_panel(
            title=f"{service} P{percentile} Latency",
            panel_type="graph",
            query=f'histogram_quantile(0.{percentile}, rate(http_request_duration_seconds_bucket{{service="{service}"}}[5m]))',
            thresholds=[0.5, 1.0],
        )

    def add_slo_panel(self, slo_name: str) -> Dict:
        return self.add_panel(
            title=f"SLO Compliance: {slo_name}",
            panel_type="stat",
            query=f'1 - (sum(rate(errors_total{{slo="{slo_name}"}}[30d])) / sum(rate(requests_total{{slo="{slo_name}"}}[30d])))',
            thresholds=[0.999, 0.9999],
        )

    def add_node_utilisation_panel(self, cluster: str) -> Dict:
        return self.add_panel(
            title=f"{cluster} Node CPU Utilisation",
            panel_type="heatmap",
            query=f'avg(rate(node_cpu_seconds_total{{cluster="{cluster}",mode!="idle"}}[5m])) by (node)',
            thresholds=[0.7, 0.9],
        )

    def export(self) -> Dict:
        return {
            "dashboard": self.dashboard_name,
            "panel_count": len(self.panels),
            "panels": self.panels,
        }

    def panel_count(self) -> int:
        return len(self.panels)


@dataclass
class AutoRollbackController:
    """Automated rollback on SLO breach or error rate threshold."""
    service_name: str
    error_rate_threshold: float = 0.01
    latency_threshold_ms: float = 500.0
    rollback_history: List[Dict] = field(default_factory=list)
    current_version: str = "v1.0.0"

    def evaluate_and_rollback(
        self,
        error_rate: float,
        latency_ms: float,
        candidate_version: str,
        stable_version: str,
    ) -> Dict:
        """Evaluate metrics and trigger rollback if thresholds exceeded."""
        triggered = False
        reasons = []

        if error_rate > self.error_rate_threshold:
            triggered = True
            reasons.append(f"error_rate={error_rate:.4f} > threshold={self.error_rate_threshold}")

        if latency_ms > self.latency_threshold_ms:
            triggered = True
            reasons.append(f"latency_ms={latency_ms:.1f} > threshold={self.latency_threshold_ms}")

        result: Dict = {
            "service": self.service_name,
            "candidate_version": candidate_version,
            "stable_version": stable_version,
            "triggered": triggered,
            "reasons": reasons,
        }

        if triggered:
            self.current_version = stable_version
            result["action"] = "rollback"
            result["rolled_back_to"] = stable_version
        else:
            self.current_version = candidate_version
            result["action"] = "promote"
            result["promoted_to"] = candidate_version

        self.rollback_history.append(result)
        return result

    def rollback_count(self) -> int:
        return sum(1 for r in self.rollback_history if r.get("triggered"))

    def promote_count(self) -> int:
        return sum(1 for r in self.rollback_history if not r.get("triggered"))

    def last_action(self) -> Optional[str]:
        if not self.rollback_history:
            return None
        return self.rollback_history[-1].get("action")
