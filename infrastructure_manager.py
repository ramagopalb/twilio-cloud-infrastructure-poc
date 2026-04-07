"""
infrastructure_manager.py

Simulates the Terraform IaC + EKS platform layer for Twilio's
cloud infrastructure engineering role. Demonstrates:
- Terraform module definitions and state management
- EKS cluster lifecycle with multi-AZ node groups
- CI/CD pipeline with canary rollout and automated rollback
- Incident triage and MTTR tracking
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple
from enum import Enum
import time


class NodeState(Enum):
    PENDING = "pending"
    READY = "ready"
    NOT_READY = "not_ready"
    TERMINATING = "terminating"


class PipelineStage(Enum):
    LINT = "lint"
    TEST = "test"
    BUILD = "build"
    PUSH = "push"
    HELM_PACKAGE = "helm_package"
    ARGOCD_SYNC = "argocd_sync"
    CANARY = "canary"
    PROMOTE = "promote"


class IncidentSeverity(Enum):
    SEV1 = "sev1"
    SEV2 = "sev2"
    SEV3 = "sev3"


@dataclass
class TerraformModule:
    """Reusable Terraform IaC module definition."""
    name: str
    resource_type: str  # vpc, eks, rds, s3, iam
    variables: Dict[str, str] = field(default_factory=dict)
    outputs: Dict[str, str] = field(default_factory=dict)
    version: str = "1.0.0"
    state_key: str = ""

    def __post_init__(self):
        if not self.state_key:
            self.state_key = f"terraform/{self.resource_type}/{self.name}.tfstate"

    def plan(self) -> Dict:
        """Simulate terraform plan."""
        return {
            "module": self.name,
            "resource_type": self.resource_type,
            "action": "create",
            "variables": self.variables,
            "state_key": self.state_key,
        }

    def apply(self, dry_run: bool = False) -> Dict:
        """Simulate terraform apply."""
        result = self.plan()
        result["applied"] = not dry_run
        result["outputs"] = self.outputs
        return result

    def validate(self) -> Tuple[bool, List[str]]:
        """Validate module configuration."""
        errors = []
        if not self.name:
            errors.append("Module name is required")
        if not self.resource_type:
            errors.append("Resource type is required")
        if self.resource_type not in ("vpc", "eks", "rds", "s3", "iam", "elasticache"):
            errors.append(f"Unknown resource type: {self.resource_type}")
        return len(errors) == 0, errors


@dataclass
class NodeGroup:
    """EKS node group with autoscaling."""
    name: str
    availability_zone: str
    min_size: int
    max_size: int
    desired_size: int
    instance_type: str = "t3.large"
    nodes: List[Dict] = field(default_factory=list)

    def __post_init__(self):
        self.nodes = [
            {"id": f"node-{self.name}-{i}", "state": NodeState.READY, "az": self.availability_zone}
            for i in range(self.desired_size)
        ]

    def scale_out(self, count: int = 1) -> bool:
        """Add nodes up to max_size."""
        new_size = len(self.nodes) + count
        if new_size > self.max_size:
            return False
        for i in range(count):
            self.nodes.append({
                "id": f"node-{self.name}-{len(self.nodes)}",
                "state": NodeState.READY,
                "az": self.availability_zone,
            })
        return True

    def scale_in(self, count: int = 1) -> bool:
        """Remove nodes down to min_size."""
        new_size = len(self.nodes) - count
        if new_size < self.min_size:
            return False
        for _ in range(count):
            if self.nodes:
                self.nodes[-1]["state"] = NodeState.TERMINATING
                self.nodes.pop()
        return True

    def ready_node_count(self) -> int:
        return sum(1 for n in self.nodes if n["state"] == NodeState.READY)


@dataclass
class EKSClusterSimulator:
    """Multi-AZ EKS cluster with autoscaling simulation."""
    cluster_name: str
    region: str
    kubernetes_version: str = "1.29"
    node_groups: List[NodeGroup] = field(default_factory=list)

    def add_node_group(self, node_group: NodeGroup) -> None:
        self.node_groups.append(node_group)

    def total_ready_nodes(self) -> int:
        return sum(ng.ready_node_count() for ng in self.node_groups)

    def cluster_autoscaler_decision(self, pending_pods: int, cpu_threshold: float = 0.8) -> Dict:
        """Simulate Cluster Autoscaler scale-out decision."""
        if pending_pods <= 0:
            return {"action": "none", "reason": "no_pending_pods"}
        # Find node group with capacity
        for ng in self.node_groups:
            if len(ng.nodes) < ng.max_size:
                scaled = ng.scale_out(1)
                if scaled:
                    return {
                        "action": "scale_out",
                        "node_group": ng.name,
                        "new_size": len(ng.nodes),
                        "triggered_by": f"{pending_pods}_pending_pods",
                    }
        return {"action": "none", "reason": "all_node_groups_at_max"}

    def multi_az_distribution(self) -> Dict[str, int]:
        """Return node count per AZ."""
        dist: Dict[str, int] = {}
        for ng in self.node_groups:
            az = ng.availability_zone
            dist[az] = dist.get(az, 0) + ng.ready_node_count()
        return dist

    def get_cluster_info(self) -> Dict:
        return {
            "cluster_name": self.cluster_name,
            "region": self.region,
            "kubernetes_version": self.kubernetes_version,
            "total_ready_nodes": self.total_ready_nodes(),
            "node_groups": len(self.node_groups),
            "az_distribution": self.multi_az_distribution(),
        }


@dataclass
class CICDPipeline:
    """GitHub Actions CI/CD pipeline simulation."""
    pipeline_name: str
    stages: List[PipelineStage] = field(default_factory=list)
    stage_results: Dict[str, bool] = field(default_factory=dict)
    canary_traffic_pct: float = 0.0

    def __post_init__(self):
        if not self.stages:
            self.stages = list(PipelineStage)

    def run_stage(self, stage: PipelineStage, success: bool = True) -> Dict:
        """Execute a pipeline stage."""
        self.stage_results[stage.value] = success
        return {
            "stage": stage.value,
            "status": "passed" if success else "failed",
            "pipeline": self.pipeline_name,
        }

    def run_all_stages(self, fail_at: Optional[PipelineStage] = None) -> Dict:
        """Run all stages, optionally failing at a specific stage."""
        results = []
        for stage in self.stages:
            success = (stage != fail_at)
            result = self.run_stage(stage, success)
            results.append(result)
            if not success:
                break
        passed = all(self.stage_results.get(s.value, False) for s in self.stages[:len(results)])
        return {"pipeline": self.pipeline_name, "stages": results, "overall": "passed" if passed else "failed"}

    def canary_rollout(self, target_pct: float, error_rate: float, threshold: float = 0.01) -> Dict:
        """Promote or rollback canary based on error rate."""
        if error_rate > threshold:
            self.canary_traffic_pct = 0.0
            return {"action": "rollback", "error_rate": error_rate, "threshold": threshold}
        self.canary_traffic_pct = target_pct
        return {"action": "promote", "canary_pct": target_pct, "error_rate": error_rate}

    def get_passed_stages(self) -> List[str]:
        return [s for s, passed in self.stage_results.items() if passed]


@dataclass
class IncidentRunbook:
    """Structured incident triage and MTTR tracker."""
    incident_id: str
    severity: IncidentSeverity
    description: str
    start_time: float = field(default_factory=time.time)
    resolved_time: Optional[float] = None
    timeline: List[Dict] = field(default_factory=list)
    root_cause: str = ""
    repeat_incident: bool = False

    def add_timeline_entry(self, action: str, owner: str) -> None:
        self.timeline.append({
            "timestamp": time.time(),
            "action": action,
            "owner": owner,
        })

    def resolve(self, root_cause: str) -> None:
        self.resolved_time = time.time()
        self.root_cause = root_cause
        self.add_timeline_entry("incident_resolved", "on_call_engineer")

    def mttr_seconds(self) -> Optional[float]:
        if self.resolved_time is None:
            return None
        return self.resolved_time - self.start_time

    def generate_pir(self) -> Dict:
        """Generate post-incident review."""
        return {
            "incident_id": self.incident_id,
            "severity": self.severity.value,
            "description": self.description,
            "root_cause": self.root_cause,
            "mttr_seconds": self.mttr_seconds(),
            "timeline_entries": len(self.timeline),
            "repeat_incident": self.repeat_incident,
            "action_items": self._generate_action_items(),
        }

    def _generate_action_items(self) -> List[str]:
        items = ["Add monitoring alert for root cause pattern"]
        if self.repeat_incident:
            items.append("Review why previous fix did not prevent recurrence")
        if self.severity == IncidentSeverity.SEV1:
            items.append("Conduct blameless post-mortem within 48 hours")
        return items


class TerraformStateManager:
    """Simulates Terraform remote state with DynamoDB locking."""

    def __init__(self):
        self._state: Dict[str, Dict] = {}
        self._locks: Dict[str, str] = {}

    def lock(self, state_key: str, lock_id: str) -> bool:
        if state_key in self._locks:
            return False
        self._locks[state_key] = lock_id
        return True

    def unlock(self, state_key: str, lock_id: str) -> bool:
        if self._locks.get(state_key) != lock_id:
            return False
        del self._locks[state_key]
        return True

    def write_state(self, state_key: str, state: Dict) -> bool:
        if state_key in self._locks:
            return False
        self._state[state_key] = state
        return True

    def read_state(self, state_key: str) -> Optional[Dict]:
        return self._state.get(state_key)

    def is_locked(self, state_key: str) -> bool:
        return state_key in self._locks
