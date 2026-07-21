# Deploying the ASL backend on AWS

A practical, copy-paste guide to deploy, update, and operate the `backend/`
FastAPI app on AWS, using:

- **App Runner** — runs the container, autoscales, gives you an HTTPS URL.
- **Aurora Serverless v2 (PostgreSQL)** — the database, with the **RDS Data API**
  enabled so you can run SQL from the console Query Editor or the CLI without any
  network access to the (private) DB.
- **ECR** — stores the container image.
- **Secrets Manager** — holds sensitive env vars; nothing secret lives in the
  image or in git.

```
You ──docker push──> ECR ──auto-deploy──> App Runner ──VPC connector──> Aurora (private)
                                              │  │                          ▲
                  plain env vars ─────────────┘  └── secret refs            │ Data API
              (AOAI endpoint/deploy/version)         (DATABASE_URL,         │ (IAM-auth,
                                                      AOAI key)          ───┘  no VPC needed)
                                                                         You / Query Editor
```

The app reaches Aurora over the **VPC connector** (normal Postgres via
`DATABASE_URL`). You reach it for admin/seeding over the **Data API** (an
IAM-authenticated AWS endpoint — no VPC, no psql, no opening the DB).

> **VPC egress forces ALL outbound traffic through the connector subnets.**
> Because egress is `VPC`, the app's calls to Azure OpenAI (public internet)
> also go through those subnets — they are *not* sent over App Runner's default
> public egress. App Runner's connector ENIs have **no public IP**, so an
> Internet Gateway route alone is useless to them; the connector subnets must
> route `0.0.0.0/0` through a **NAT gateway** in a public subnet. Without it the
> DB works but every Azure call times out (text-to-query fails). The NAT
> gateway below is what makes Azure reachable.

> **This is already deployed.** Live URL: `https://ayfivuvpmz.eu-central-1.awsapprunner.com`
> in account `975037863340`, region `eu-central-1`.
> - Ship a code change → [Part B](#part-b--update-the-app-after-code-changes)
> - Seed login / wipe appointments → [Part C](#part-c--database-admin-via-the-data-api)
> - Manage env vars / secrets → [Part D](#part-d--manage-env-vars--secrets)
> - Recreate everything from zero → [Part A](#part-a--one-time-setup-from-scratch)

---

## Resource reference (what's deployed)

| Thing | Value |
|---|---|
| App Runner service ARN | `arn:aws:apprunner:eu-central-1:975037863340:service/asl-backend/3eac02a16bc34beba70eb854d8c19db6` |
| App URL | `https://ayfivuvpmz.eu-central-1.awsapprunner.com` |
| ECR image | `975037863340.dkr.ecr.eu-central-1.amazonaws.com/asl-backend:latest` |
| Aurora cluster id / ARN | `asl-aurora` / `arn:aws:rds:eu-central-1:975037863340:cluster:asl-aurora` |
| Aurora writer endpoint | `asl-aurora.cluster-ct8kqq46o7um.eu-central-1.rds.amazonaws.com:5432` (db `asl`) |
| Aurora managed-password secret | `arn:aws:secretsmanager:eu-central-1:975037863340:secret:rds!cluster-f4a1b70d-2001-4226-b355-24fca78ee4f6-HEyPqE` |
| App secrets | `asl/database-url`, `asl/azure-openai-api-key` |
| VPC connector | `asl-connector` (SG `sg-02a65c1a12d5b54ea`) |
| Connector subnets | `subnet-02f36af4b9b8bd878`, `subnet-088b5cb6446ec9591`, `subnet-001ba57e06614479b` (route `0.0.0.0/0` → NAT via `rtb-0d8f71d1061e69118`) |
| NAT gateway (internet egress for Azure) | `nat-0b293639d7ad6aa5c` in public subnet `subnet-03ca1bf648bb14fc4` (`172.31.48.0/28`), EIP `eipalloc-05b87ea911db3d724` |
| Private route table | `rtb-0d8f71d1061e69118` (`asl-connector-private`, `0.0.0.0/0` → NAT) |
| DB security group | `sg-0a7c053f90e87d8d8` (allows `5432` from the connector SG) |
| IAM roles | `AppRunnerECRAccessRole-asl` (pull), `AppRunnerInstanceRole-asl` (read secrets) |

Every command below assumes these are set for the shell session (PowerShell):

```powershell
$env:AWS_PROFILE = "975037863340_AdministratorAccess-FW"
$env:AWS_DEFAULT_REGION = "eu-central-1"
aws sts get-caller-identity   # sanity check — should print the admin ARN
```

> **Admin credentials are SSO and short-lived.** When commands fail with
> `ExpiredToken`, re-copy the credentials block from the AWS access portal into
> `~/.aws/credentials` under the same `[975037863340_AdministratorAccess-FW]`
> header, then retry.

---

## Environment variables

The app reads exactly these five (`src/text_to_query.py`, `src/utils/db.py`):

| Variable | Secret? | Set as | Source |
|---|---|---|---|
| `DATABASE_URL` | 🔒 yes | Secrets Manager ref | `asl/database-url` (points at the Aurora writer endpoint) |
| `AZURE_OPENAI_API_KEY` | 🔒 yes | Secrets Manager ref | `asl/azure-openai-api-key` |
| `AZURE_OPENAI_ENDPOINT` | no | plain env var | App Runner config |
| `AZURE_OPENAI_DEPLOYMENT` | no | plain env var | App Runner config |
| `AZURE_OPENAI_API_VERSION` | no | plain env var | App Runner config |

**The rule:** secret *values* never go in the Dockerfile, the image, git, or the
App Runner config — only the **ARN** of the secret does. App Runner fetches the
value at container start using its instance role. See
[Part D](#part-d--manage-env-vars--secrets) to add or rotate one.

---

## Part B — Update the app (after code changes)

The everyday flow. Auto-deploy is enabled, so a push to ECR triggers a new
App Runner rollout automatically.

```powershell
$ECR = "975037863340.dkr.ecr.eu-central-1.amazonaws.com"

# 1. Log Docker in to ECR (token lasts 12h)
aws ecr get-login-password | docker login --username AWS --password-stdin $ECR

# 2. Build for App Runner (linux/amd64, single-arch manifest)
docker build --platform linux/amd64 --provenance=false -t "$ECR/asl-backend:latest" .

# 3. Push — App Runner redeploys on its own
docker push "$ECR/asl-backend:latest"
```

> **Push drops on the big layer?** The corporate proxy (`192.168.65.1:3128`)
> occasionally cuts the large dependency layer mid-upload. Just re-run
> `docker push` — it resumes from where it stopped.

Watch the rollout / verify:

```powershell
$ARN = "arn:aws:apprunner:eu-central-1:975037863340:service/asl-backend/3eac02a16bc34beba70eb854d8c19db6"
aws apprunner describe-service --service-arn $ARN --query "Service.Status" --output text
# OPERATION_IN_PROGRESS -> RUNNING (~3-5 min)
curl.exe -s -o NUL -w "HTTP %{http_code}\n" https://ayfivuvpmz.eu-central-1.awsapprunner.com/
```

---

## Part C — Database admin via the Data API

Aurora is **private** (reachable only from the App Runner connector), but the
**Data API** lets you run SQL over an IAM-authenticated AWS endpoint — no psql,
no VPC, no opening the database. Two ways to use it:

- **Console:** RDS → Query Editor → cluster `asl-aurora`, connect with the
  managed-password secret, database `asl`. (This only works because Aurora has
  the Data API enabled; a plain RDS instance can't use the Query Editor.)
- **CLI:** `aws rds-data execute-statement` (below).

A small helper for PowerShell:

```powershell
$CLUSTER = "arn:aws:rds:eu-central-1:975037863340:cluster:asl-aurora"
$SECRET  = "arn:aws:secretsmanager:eu-central-1:975037863340:secret:rds!cluster-f4a1b70d-2001-4226-b355-24fca78ee4f6-HEyPqE"
function Sql($q) { aws rds-data execute-statement --resource-arn $CLUSTER --secret-arn $SECRET --database asl --sql $q }
```

### Seed the admin login (idempotent)

The `credentials` table holds the demo login. Seed it once:

```powershell
Sql "CREATE TABLE IF NOT EXISTS credentials (email TEXT PRIMARY KEY, password TEXT NOT NULL)"
Sql "INSERT INTO credentials (email, password) VALUES ('admin@aslsalerno.it','test') ON CONFLICT (email) DO UPDATE SET password=excluded.password"
Sql "SELECT email FROM credentials"   # verify
```

> Passwords are stored in clear text **for the demo only**. The current seed is
> `admin@aslsalerno.it` / `test`. Change the password by re-running the INSERT
> with a new value (the `ON CONFLICT` clause updates the existing row).

### Delete all appointments

The `appointments` table auto-creates on the first `.xlsx` upload, so this only
works after at least one upload:

```powershell
Sql "TRUNCATE appointments"            # wipe all rows, keep the table
# or, to drop it entirely (it will be recreated on the next upload):
Sql "DROP TABLE IF EXISTS appointments"
```

### Inspect data

```powershell
Sql "SELECT count(*) FROM appointments"
Sql "SELECT email FROM credentials"
```

---

## Part D — Manage env vars / secrets

### Rotate a secret value (e.g. new Azure key, or new DB password)

No rebuild needed — update the secret, then redeploy so the new value is pulled:

```powershell
aws secretsmanager put-secret-value --secret-id asl/azure-openai-api-key `
  --secret-string "NEW_KEY_VALUE"
aws apprunner start-deployment --service-arn $ARN   # re-fetches secrets
```

### Change a non-secret env var

Console → App Runner → asl-backend → Configuration → Edit → Environment
variables, or via CLI by updating the `RuntimeEnvironmentVariables` block
(see `source.json` in Part A).

### Add a brand-new secret

```powershell
aws secretsmanager create-secret --name asl/my-new-secret --secret-string "VALUE"
```

Then (a) add the new ARN to the instance-role policy `read-asl-secrets`, and
(b) reference it in the service's `RuntimeEnvironmentSecrets`. Both shown in
Part A.

---

## Part A — One-time setup from scratch

Only needed to recreate the whole stack. Steps assume the prerequisites above.

### 1. Create the Aurora Serverless v2 cluster (with Data API)

```powershell
$VPC = "vpc-062d1bbd44127a407"   # your default VPC

# Security group: DB reachable only from the App Runner connector (added in step 5)
$DB_SG = (aws ec2 create-security-group --group-name asl-rds-sg `
  --description "ASL Aurora Postgres" --vpc-id $VPC --query GroupId --output text)

# Cluster: serverless v2 (0.5-2 ACU), managed password, Data API on.
# Engine must be >= 16.4 for the Data API on Aurora PostgreSQL 16.x.
aws rds create-db-cluster `
  --db-cluster-identifier asl-aurora `
  --engine aurora-postgresql --engine-version 16.8 `
  --serverless-v2-scaling-configuration MinCapacity=0.5,MaxCapacity=2 `
  --master-username aslmaster --manage-master-user-password `
  --database-name asl `
  --vpc-security-group-ids $DB_SG `
  --enable-http-endpoint --no-deletion-protection

# One serverless instance for the cluster
aws rds create-db-instance `
  --db-instance-identifier asl-aurora-1 --db-cluster-identifier asl-aurora `
  --db-instance-class db.serverless --engine aurora-postgresql --no-publicly-accessible
```

`--manage-master-user-password` makes Aurora generate the password and store it
in Secrets Manager automatically — nothing sensitive transits your shell.
`--enable-http-endpoint` turns on the Data API. Wait for the instance to be
`available`, then note the endpoint and the managed-secret ARN:

```powershell
aws rds describe-db-clusters --db-cluster-identifier asl-aurora `
  --query "DBClusters[0].{Endpoint:Endpoint,HttpEndpoint:HttpEndpointEnabled,SecretArn:MasterUserSecret.SecretArn}" --output table
```

### 2. Store the secrets

```powershell
# Compose DATABASE_URL from the Aurora-managed password (value never printed)
$CLUSTER_SECRET = "<MasterUserSecret.SecretArn from step 1>"
$WRITER = "<cluster Endpoint from step 1>"
$json = aws secretsmanager get-secret-value --secret-id $CLUSTER_SECRET --query SecretString --output text | ConvertFrom-Json
$pw = [uri]::EscapeDataString($json.password)
$dburl = "postgresql://aslmaster:$pw@${WRITER}:5432/asl"
aws secretsmanager create-secret --name asl/database-url --secret-string $dburl

# Azure OpenAI key
aws secretsmanager create-secret --name asl/azure-openai-api-key --secret-string "<AZURE_KEY>"
```

### 3. Push the image to ECR

```powershell
$ECR = "975037863340.dkr.ecr.eu-central-1.amazonaws.com"
aws ecr create-repository --repository-name asl-backend --image-scanning-configuration scanOnPush=true
aws ecr get-login-password | docker login --username AWS --password-stdin $ECR
docker build --platform linux/amd64 --provenance=false -t "$ECR/asl-backend:latest" .
docker push "$ECR/asl-backend:latest"
```

### 4. Create the IAM roles

```powershell
# ECR access role (lets App Runner pull the image)
aws iam create-role --role-name AppRunnerECRAccessRole-asl `
  --assume-role-policy-document '{\"Version\":\"2012-10-17\",\"Statement\":[{\"Effect\":\"Allow\",\"Principal\":{\"Service\":\"build.apprunner.amazonaws.com\"},\"Action\":\"sts:AssumeRole\"}]}'
aws iam attach-role-policy --role-name AppRunnerECRAccessRole-asl `
  --policy-arn arn:aws:iam::aws:policy/service-role/AWSAppRunnerServicePolicyForECRAccess

# Instance role (assumed by the container; scoped to read ONLY the two secrets)
aws iam create-role --role-name AppRunnerInstanceRole-asl `
  --assume-role-policy-document '{\"Version\":\"2012-10-17\",\"Statement\":[{\"Effect\":\"Allow\",\"Principal\":{\"Service\":\"tasks.apprunner.amazonaws.com\"},\"Action\":\"sts:AssumeRole\"}]}'
aws iam put-role-policy --role-name AppRunnerInstanceRole-asl --policy-name read-asl-secrets `
  --policy-document '{\"Version\":\"2012-10-17\",\"Statement\":[{\"Effect\":\"Allow\",\"Action\":\"secretsmanager:GetSecretValue\",\"Resource\":[\"<DATABASE_URL_SECRET_ARN>\",\"<AOAI_KEY_SECRET_ARN>\"]}]}'
```

### 5. Create the VPC connector and open Aurora to it

```powershell
$CONN_SG = (aws ec2 create-security-group --group-name asl-apprunner-connector-sg `
  --description "ASL App Runner egress" --vpc-id $VPC --query GroupId --output text)

aws apprunner create-vpc-connector --vpc-connector-name asl-connector `
  --subnets subnet-02f36af4b9b8bd878 subnet-088b5cb6446ec9591 subnet-001ba57e06614479b `
  --security-groups $CONN_SG

# Allow Postgres from the connector SG only
aws ec2 authorize-security-group-ingress --group-id $DB_SG `
  --protocol tcp --port 5432 --source-group $CONN_SG
```

**Give the connector subnets internet egress (NAT) so the app can reach Azure.**
VPC egress forces *all* outbound traffic — including the Azure OpenAI calls —
through the connector subnets, and the connector ENIs have no public IP. They
need a NAT gateway; an Internet Gateway alone won't work. Skip this and the DB
works but text-to-query times out.

```powershell
# A small public subnet (must route to the IGW) to host the NAT gateway.
# Pick a free CIDR in the VPC range; here 172.31.48.0/28 (the default /20
# subnets occupy 172.31.0.0/20, 16.0/20, 32.0/20).
$NAT_SUBNET = (aws ec2 create-subnet --vpc-id $VPC --cidr-block 172.31.48.0/28 `
  --availability-zone eu-central-1a --query "Subnet.SubnetId" --output text)
# New subnets implicitly use the main route table (which has the IGW route) — good.

# NAT gateway with an Elastic IP
$EIP = (aws ec2 allocate-address --domain vpc --query AllocationId --output text)
$NAT = (aws ec2 create-nat-gateway --subnet-id $NAT_SUBNET --allocation-id $EIP `
  --query "NatGateway.NatGatewayId" --output text)
aws ec2 wait nat-gateway-available --nat-gateway-ids $NAT

# Private route table: 0.0.0.0/0 -> NAT, then attach the THREE connector subnets
$PRIV_RT = (aws ec2 create-route-table --vpc-id $VPC --query "RouteTable.RouteTableId" --output text)
aws ec2 create-route --route-table-id $PRIV_RT --destination-cidr-block 0.0.0.0/0 --nat-gateway-id $NAT
foreach ($s in @("subnet-02f36af4b9b8bd878","subnet-088b5cb6446ec9591","subnet-001ba57e06614479b")) {
  aws ec2 associate-route-table --route-table-id $PRIV_RT --subnet-id $s
}
```

> The NAT subnet must stay on a route table that points at the IGW; the connector
> subnets must point at the NAT. Never let them share one subnet (that's a loop).
> The running service picks up the new route immediately — no redeploy needed.

### 6. Create the App Runner service

Create `source.json` (note: **secrets are ARNs, not values**):

```json
{
  "ImageRepository": {
    "ImageIdentifier": "975037863340.dkr.ecr.eu-central-1.amazonaws.com/asl-backend:latest",
    "ImageRepositoryType": "ECR",
    "ImageConfiguration": {
      "Port": "8080",
      "RuntimeEnvironmentVariables": {
        "AZURE_OPENAI_ENDPOINT": "https://4ollmnazionale.openai.azure.com/",
        "AZURE_OPENAI_DEPLOYMENT": "4o-mini_Mondadori-wiki",
        "AZURE_OPENAI_API_VERSION": "2025-01-01-preview"
      },
      "RuntimeEnvironmentSecrets": {
        "DATABASE_URL": "<DATABASE_URL_SECRET_ARN>",
        "AZURE_OPENAI_API_KEY": "<AOAI_KEY_SECRET_ARN>"
      }
    }
  },
  "AutoDeploymentsEnabled": true,
  "AuthenticationConfiguration": {
    "AccessRoleArn": "arn:aws:iam::975037863340:role/AppRunnerECRAccessRole-asl"
  }
}
```

```powershell
aws apprunner create-service --service-name asl-backend `
  --source-configuration file://source.json `
  --instance-configuration '{\"Cpu\":\"1024\",\"Memory\":\"2048\",\"InstanceRoleArn\":\"arn:aws:iam::975037863340:role/AppRunnerInstanceRole-asl\"}' `
  --network-configuration '{\"EgressConfiguration\":{\"EgressType\":\"VPC\",\"VpcConnectorArn\":\"<VPC_CONNECTOR_ARN>\"}}' `
  --health-check-configuration '{\"Protocol\":\"TCP\"}'
```

After ~3–5 min the service is `RUNNING` and returns its `ServiceUrl`.

### 7. Seed the database

Use the Data API — see [Part C](#part-c--database-admin-via-the-data-api). The
`credentials` table needs seeding once; `appointments` auto-creates on the first
`.xlsx` upload.

---

## Teardown

```powershell
aws apprunner delete-service --service-arn $ARN
aws apprunner delete-vpc-connector --vpc-connector-arn <VPC_CONNECTOR_ARN>
# NAT egress (delete the NAT first, then release the EIP, then the subnet/RT)
aws ec2 delete-nat-gateway --nat-gateway-id nat-0b293639d7ad6aa5c
aws ec2 release-address --allocation-id eipalloc-05b87ea911db3d724   # after the NAT is fully deleted
aws ec2 delete-route-table --route-table-id rtb-0d8f71d1061e69118
aws ec2 delete-subnet --subnet-id subnet-03ca1bf648bb14fc4
aws rds delete-db-instance --db-instance-identifier asl-aurora-1 --skip-final-snapshot
aws rds delete-db-cluster --db-cluster-identifier asl-aurora --skip-final-snapshot
aws ecr delete-repository --repository-name asl-backend --force
aws secretsmanager delete-secret --secret-id asl/database-url --force-delete-without-recovery
aws secretsmanager delete-secret --secret-id asl/azure-openai-api-key --force-delete-without-recovery
# then delete the two IAM roles and the two security groups
```

---

## Troubleshooting

| Symptom | Fix |
|---|---|
| `ExpiredToken` / `ExpiredTokenException` | Re-copy the SSO credentials block from the AWS access portal into `~/.aws/credentials`. |
| `docker push` fails mid-layer (`EOF` / closed connection) | Corporate proxy dropped the big layer. Re-run `docker push`; it resumes. |
| App Runner stuck / rolls back | Check **App Runner → Logs**. Common cause: app can't reach Aurora — confirm the connector SG (`sg-02a65c1a12d5b54ea`) is allowed inbound `5432` on the DB SG (`sg-0a7c053f90e87d8d8`). |
| Text-to-query fails / hangs but DB actions work | App can't reach Azure: VPC egress routes Azure calls through the connector subnets, which need a NAT route. Confirm `nat-0b293639d7ad6aa5c` is `available` and the connector subnets associate to `rtb-0d8f71d1061e69118` (`0.0.0.0/0` → NAT). See Part A step 5. |
| Query Editor greyed out | Only works on Aurora with the Data API enabled — confirm `HttpEndpointEnabled: true` on the cluster. |
| Secret value not updating | `aws apprunner start-deployment` after changing a secret — values are fetched at deploy time. |
| `Sql "TRUNCATE appointments"` errors with "relation does not exist" | The table hasn't been created yet — upload an `.xlsx` first. |
