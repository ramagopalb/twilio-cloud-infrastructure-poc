"""
Tests for Twilio Cloud Infrastructure Platform POC.
Covers: TerraformModule, EKSClusterSimulator, CICDPipeline,
IncidentRunbook, TerraformStateManager, PrometheusMetricsCollector,
SLOBurnRateAlertRule, GrafanaDashboard, AutoRollbackController.
"""

import pytest
import time
from infrastructure_manager import (
    TerraformModule,
    TerraformStateManager,
    NodeGroup,
    NodeState,
    EKSClusterSimulator,
    CICDPipeline,
    PipelineStage,
    IncidentRunbook,
    IncidentSeverity,
)
from observability_stack import (
    PrometheusMetricsCollector,
    SLOBurnRateAlertRule,
    GrafanaDashboard,
    AutoRollbackController,
)


# ---------------------------------------------------------------------------
# TerraformModule tests
# ---------------------------------------------------------------------------

class TestTerraformModule:
    def test_plan_returns_resource_type(self):
        m = TerraformModule(name="prod-vpc", resource_type="vpc")
        plan = m.plan()
        assert plan["resource_type"] == "vpc"

    def test_apply_dry_run_not_applied(self):
        m = TerraformModule(name="prod-eks", resource_type="eks")
        result = m.apply(dry_run=True)
        assert result["applied"] is False

    def test_apply_live_is_applied(self):
        m = TerraformModule(name="prod-rds", resource_type="rds")
        result = m.apply(dry_run=False)
        assert result["applied"] is True

    def test_validate_passes_valid_module(self):
        m = TerraformModule(name="logs-s3", resource_type="s3")
        ok, errors = m.validate()
        assert ok is True
        assert errors == []

    def test_validate_fails_unknown_resource_type(self):
        m = TerraformModule(name="bad", resource_type="unknown_type")
        ok, errors = m.validate()
        assert ok is False
        assert len(errors) > 0

    def test_state_key_auto_generated(self):
        m = TerraformModule(name="app-iam", resource_type="iam")
        assert "iam" in m.state_key
        assert "app-iam" in m.state_key


# ---------------------------------------------------------------------------
# TerraformStateManager tests
# ---------------------------------------------------------------------------

class TestTerraformStateManager:
    def test_lock_and_unlock(self):
        sm = TerraformStateManager()
        assert sm.lock("env/prod.tfstate", "lock-1") is True
        assert sm.unlock("env/prod.tfstate", "lock-1") is True
        assert sm.is_locked("env/prod.tfstate") is False

    def test_double_lock_fails(self):
        sm = TerraformStateManager()
        sm.lock("env/dev.tfstate", "lock-1")
        assert sm.lock("env/dev.tfstate", "lock-2") is False

    def test_write_blocked_while_locked(self):
        sm = TerraformStateManager()
        sm.lock("env/staging.tfstate", "lock-x")
        result = sm.write_state("env/staging.tfstate", {"resources": []})
        assert result is False


# ---------------------------------------------------------------------------
# EKSClusterSimulator tests
# ---------------------------------------------------------------------------

class TestEKSClusterSimulator:
    def _make_cluster(self):
        cluster = EKSClusterSimulator(cluster_name="stytch-prod", region="us-east-1")
        cluster.add_node_group(NodeGroup("ng-a", "us-east-1a", 1, 5, 2))
        cluster.add_node_group(NodeGroup("ng-b", "us-east-1b", 1, 5, 2))
        return cluster

    def test_total_ready_nodes(self):
        cluster = self._make_cluster()
        assert cluster.total_ready_nodes() == 4

    def test_scale_out_increases_nodes(self):
        cluster = self._make_cluster()
        ng = cluster.node_groups[0]
        before = ng.ready_node_count()
        ng.scale_out(1)
        assert ng.ready_node_count() == before + 1

    def test_scale_out_respects_max(self):
        ng = NodeGroup("ng-max", "us-east-1c", 1, 2, 2)
        result = ng.scale_out(1)
        assert result is False

    def test_multi_az_distribution(self):
        cluster = self._make_cluster()
        dist = cluster.multi_az_distribution()
        assert "us-east-1a" in dist
        assert "us-east-1b" in dist

    def test_autoscaler_scale_out_on_pending_pods(self):
        cluster = self._make_cluster()
        decision = cluster.cluster_autoscaler_decision(pending_pods=3)
        assert decision["action"] == "scale_out"

    def test_autoscaler_no_action_when_no_pending(self):
        cluster = self._make_cluster()
        decision = cluster.cluster_autoscaler_decision(pending_pods=0)
        assert decision["action"] == "none"


# ---------------------------------------------------------------------------
# CICDPipeline tests
# ---------------------------------------------------------------------------

class TestCICDPipeline:
    def test_all_stages_pass(self):
        pipeline = CICDPipeline(pipeline_name="stytch-deploy")
        result = pipeline.run_all_stages()
        assert result["overall"] == "passed"

    def test_canary_rollback_on_high_error_rate(self):
        pipeline = CICDPipeline(pipeline_name="canary-test")
        result = pipeline.canary_rollout(target_pct=10.0, error_rate=0.05, threshold=0.01)
        assert result["action"] == "rollback"
        assert pipeline.canary_traffic_pct == 0.0

    def test_canary_promote_on_healthy_error_rate(self):
        pipeline = CICDPipeline(pipeline_name="canary-healthy")
        result = pipeline.canary_rollout(target_pct=20.0, error_rate=0.001, threshold=0.01)
        assert result["action"] == "promote"
        assert pipeline.canary_traffic_pct == 20.0


# ---------------------------------------------------------------------------
# IncidentRunbook tests
# ---------------------------------------------------------------------------

class TestIncidentRunbook:
    def test_resolve_sets_root_cause(self):
        inc = IncidentRunbook("INC-001", IncidentSeverity.SEV1, "EKS node not ready")
        inc.resolve("Kubelet crash loop due to OOM")
        assert inc.root_cause == "Kubelet crash loop due to OOM"

    def test_mttr_is_positive(self):
        inc = IncidentRunbook("INC-002", IncidentSeverity.SEV2, "High latency")
        time.sleep(0.01)
        inc.resolve("DB connection pool exhausted")
        assert inc.mttr_seconds() > 0

    def test_pir_contains_action_items(self):
        inc = IncidentRunbook("INC-003", IncidentSeverity.SEV1, "Outage")
        inc.resolve("DNS misconfiguration")
        pir = inc.generate_pir()
        assert len(pir["action_items"]) > 0


# ---------------------------------------------------------------------------
# PrometheusMetricsCollector tests
# ---------------------------------------------------------------------------

class TestPrometheusMetricsCollector:
    def test_register_and_record(self):
        col = PrometheusMetricsCollector()
        col.record("http_requests_total", 100.0)
        assert col.get_latest("http_requests_total") == 100.0

    def test_error_rate_calculation(self):
        col = PrometheusMetricsCollector()
        col.record("requests_total", 1000.0)
        col.record("errors_total", 10.0)
        rate = col.calculate_error_rate("requests_total", "errors_total")
        assert abs(rate - 0.01) < 1e-9


# ---------------------------------------------------------------------------
# SLOBurnRateAlertRule tests
# ---------------------------------------------------------------------------

class TestSLOBurnRateAlertRule:
    def test_no_alerts_on_low_error_rate(self):
        rule = SLOBurnRateAlertRule("api-slo", error_budget_percentage=0.001)
        assert rule.is_budget_safe(observed_error_rate=0.0001)

    def test_alerts_fire_on_high_error_rate(self):
        rule = SLOBurnRateAlertRule("api-slo", error_budget_percentage=0.001)
        rates = {"1h": 0.02, "6h": 0.02, "24h": 0.02, "72h": 0.02}
        alerts = rule.evaluate(rates)
        assert len(alerts) > 0

    def test_burn_rate_calculation(self):
        rule = SLOBurnRateAlertRule("latency-slo", error_budget_percentage=0.001)
        burn_rate = rule.calculate_burn_rate(window_hours=1.0, observed_error_rate=0.01)
        assert burn_rate == pytest.approx(10.0)


# ---------------------------------------------------------------------------
# GrafanaDashboard tests
# ---------------------------------------------------------------------------

class TestGrafanaDashboard:
    def test_add_panels_increments_count(self):
        dash = GrafanaDashboard("stytch-overview")
        dash.add_error_rate_panel("auth-api")
        dash.add_latency_panel("auth-api")
        dash.add_slo_panel("auth-slo")
        dash.add_node_utilisation_panel("stytch-prod")
        assert dash.panel_count() == 4

    def test_export_includes_dashboard_name(self):
        dash = GrafanaDashboard("infra-dashboard")
        export = dash.export()
        assert export["dashboard"] == "infra-dashboard"


# ---------------------------------------------------------------------------
# AutoRollbackController tests
# ---------------------------------------------------------------------------

class TestAutoRollbackController:
    def test_rollback_on_high_error_rate(self):
        ctrl = AutoRollbackController("auth-service", error_rate_threshold=0.01)
        result = ctrl.evaluate_and_rollback(
            error_rate=0.05, latency_ms=200.0,
            candidate_version="v1.1.0", stable_version="v1.0.0"
        )
        assert result["action"] == "rollback"
        assert ctrl.current_version == "v1.0.0"

    def test_promote_on_healthy_metrics(self):
        ctrl = AutoRollbackController("auth-service", error_rate_threshold=0.01)
        result = ctrl.evaluate_and_rollback(
            error_rate=0.001, latency_ms=100.0,
            candidate_version="v1.1.0", stable_version="v1.0.0"
        )
        assert result["action"] == "promote"
        assert ctrl.current_version == "v1.1.0"

    def test_rollback_count_tracking(self):
        ctrl = AutoRollbackController("svc", error_rate_threshold=0.01)
        ctrl.evaluate_and_rollback(0.05, 100.0, "v2", "v1")
        ctrl.evaluate_and_rollback(0.001, 100.0, "v3", "v2")
        assert ctrl.rollback_count() == 1
        assert ctrl.promote_count() == 1
