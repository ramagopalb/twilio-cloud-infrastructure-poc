# Twilio Cloud Infrastructure Platform POC

A production-grade cloud infrastructure simulation demonstrating the core competencies required for the **Senior Infrastructure Engineer** role at Twilio (Stytch identity platform).

## Architecture Overview

```
twilio-cloud-infrastructure-poc/
├── infrastructure_manager.py   # EKS/Terraform IaC simulation, multi-region provisioning
├── observability_stack.py      # Prometheus metrics, Grafana dashboards, SLO burn-rate alerting
├── tests/
│   └── test_infrastructure.py  # 15+ passing tests covering all modules
├── requirements.txt
├── .gitignore
└── README.md
```

## Key Modules

### `infrastructure_manager.py`
Simulates the Terraform IaC + EKS platform layer:
- **TerraformModule**: Reusable IaC module definitions for VPC, EKS, RDS, S3, IAM
- **EKSClusterSimulator**: Multi-AZ node group lifecycle, Cluster Autoscaler decisions, Karpenter node provisioning
- **CICDPipeline**: GitHub Actions pipeline stages (lint, test, build, Docker push, Helm chart, ArgoCD sync, canary rollout)
- **IncidentRunbook**: Structured incident triage, root cause analysis, and MTTR tracking

### `observability_stack.py`
Simulates the Prometheus + Grafana observability layer:
- **PrometheusMetricsCollector**: Custom metric registration, time-series scraping, multi-window burn-rate calculation
- **SLOBurnRateAlertRule**: Multi-window SLO alerting (1h/6h/24h/72h windows) with automated rollback trigger
- **GrafanaDashboard**: Panel generation for error rate, latency, node utilisation, and SLO compliance
- **AutoRollbackController**: Threshold-based automated rollback with rollback history tracking

## Technologies Demonstrated

| Technology | Usage |
|---|---|
| AWS EKS | Multi-AZ cluster simulation, node group management |
| Terraform IaC | Module definitions, state management, environment parity |
| Kubernetes | Node lifecycle, autoscaling, Helm workload management |
| Prometheus | Metric collection, burn-rate calculation, SLO alerting |
| Grafana | Dashboard panel generation |
| GitHub Actions | CI/CD pipeline stage simulation |
| ArgoCD | GitOps sync and canary deployment |

## Running Tests

```bash
pip install -r requirements.txt
python -m pytest tests/ -v -p no:asyncio
```

Expected: **15 tests pass**

## Relevance to Twilio Role

This POC directly demonstrates:
1. Building and operating EKS-based infrastructure at scale (Stytch identity platform)
2. Terraform IaC modules for repeatable multi-region provisioning
3. Prometheus/Grafana observability with SLO burn-rate alerting
4. Production-grade CI/CD with canary rollout and automated rollback
5. Structured incident response with MTTR tracking
