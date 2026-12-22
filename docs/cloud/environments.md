# Environments and Cloud Mapping — ReconFlow

- Cloud provider: AWS
- Application: `invoice-reconciliation-app` (ReconFlow)

## Environments

| Environment | Runs on | Database | Secrets from | Who can deploy | Data |
| --- | --- | --- | --- | --- | --- |
| `dev` | Laptop (`uvicorn` `:8001` + Vite `:5180`) | SQLite (`database/db/dev.db`) | `.env` (git-ignored) | Every developer | Sample CSV batches |
| `staging` | Amazon ECS on Fargate (staging) | Amazon RDS for PostgreSQL (private subnet, `app_rw` role) | AWS Secrets Manager (`*_FILE` locally) | CI on merge to `main` | Anonymized / synthetic copy |
| `prod` | Amazon ECS on Fargate (Multi-AZ behind ALB) | Amazon RDS for PostgreSQL (Multi-AZ, private subnet, `audit_logs` append-only) | AWS Secrets Manager | Approved release pipeline only | Real operational invoices & payments |

## Cloud mapping

| Local concept | AWS equivalent | Purpose |
| --- | --- | --- |
| Backend container | Amazon ECS on Fargate service | Serverless containers with health checks and zero host patching |
| Frontend static build | Amazon S3 + CloudFront (or Nginx container) | Low-latency SPA delivery with HTTPS |
| PostgreSQL container | Amazon RDS for PostgreSQL | Managed backups, PITR, encryption, Multi-AZ failover |
| `*_FILE` secret mounts | AWS Secrets Manager | Rotation, audit trail, zero secrets in env/git |
| Container image | Amazon ECR (tagged by commit SHA) | Immutable, scanned image promoted across stages |
| Internal DB network | VPC private subnets + Security Groups | Database reachable only from API and migration tasks |
| `deploy/iam/api-runtime-policy.json` | ECS Task IAM Role | Least-privilege access limited to named secrets and log group |

## Promotion & Cost Controls

- One immutable image digest is built in CI (after `pytest`, `npm run build`, and `pip-audit`) and promoted `dev` -> `staging` -> `prod`.
- `staging` runs `0.25 vCPU / 0.5 GB` Fargate tasks with single-AZ `db.t4g.micro`, night/weekend scale-to-zero, and ECR lifecycle rules pruning old images.
