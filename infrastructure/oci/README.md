# NEXORA Oracle Cloud Infrastructure (OCI) Always Free Migration Plan

## Status and authorization boundary

**Preparation only. No OCI tenancy, compartment, network, compute instance, storage volume, database, public endpoint, DNS record, or paid service has been created.**

The selected hosting direction is Oracle Cloud Infrastructure (OCI) Always Free, subject to account eligibility, regional capacity, and the Always Free quotas in force when the tenancy is created. The authorized recurring operating-cost ceiling remains **C$100/month**, but the target for this deployment is **C$0 recurring OCI infrastructure spend**. This is not permission to use paid resources or convert the tenancy to Pay As You Go.

This document does not authorize:
- OCI signup, payment-card entry, billing acceptance, tenancy creation, or account upgrades;
- creating or provisioning cloud resources;
- using trial credits for resources that become chargeable after the trial;
- public customer access, outbound sales, customer communications, or customer commitments;
- enabling Twilio, Microsoft Graph mail, GitHub webhook ingress, or other external integrations;
- moving real personal or customer data before privacy, residency, backup, and security review.

All cloud provisioning requires a separate explicit approval after the resource plan and cost classification are reviewed.

## Proposed target architecture

Use one OCI Ampere A1 ARM64 VM in the tenancy's Canadian home region, if the Always Free shape is available. OCI's current published Always Free allowance is 1,500 OCPU-hours and 9,000 GB-hours per month, equivalent to a maximum of 2 OCPUs and 12 GB RAM continuously. These allowances are shared across A1 compute instances and container instances. Oracle documents up to two additional AMD E2.1.Micro VMs (1/8 OCPU and 1 GB each), but do not provision them for the first release.

Preferred home-region candidates:
- Toronto: `ca-toronto-1`
- Montreal: `ca-montreal-1`

The tenancy home region is important: Always Free compute must be created in the home region. Select one Canadian home region during account creation only after confirming the choice; do not assume it can be changed later. A Canadian region is not an Alberta-specific data-residency guarantee. Review data storage, backups, telemetry, support access, and subprocessors before processing personal information.

### Single-VM MVP topology

- OCI Ampere A1 VM: Ubuntu Server ARM64, maximum 2 OCPUs / 12 GB RAM, Always Free eligibility checked on the resource creation screen.
- Docker Engine + Docker Compose plugin.
- NEXORA API container built for `linux/arm64`.
- Existing Nginx dashboard proxy, retaining its loopback-only binding.
- PostgreSQL 16 container with a persistent data directory/volume on the VM's included storage allowance; no managed database service in the initial design.
- Host firewall / OCI security list: SSH only from the owner's approved source IP; no direct public exposure of API, PostgreSQL, or dashboard ports.
- Initial owner access by SSH tunnel only. No public web ingress, public DNS, WAF, or purchased domain in this phase.
- Backups: encrypted database dumps and configuration backups to a separately reviewed OCI Object Storage bucket only if its Always Free quota and access policy are verified. Also maintain an independently stored encrypted copy; a backup on the same VM is not a backup strategy.
- OCI Vault/Secrets only if the required secret operations fit documented Always Free allowances; otherwise use root-owned host secret files with strict permissions for the initial internal-only phase. Never commit secrets to Git.

This is a single-node development/internal MVP, not a high-availability production architecture. It has a single point of failure and does not provide an SLA.

## Existing repository compatibility

Repository: `BobbyLXwxtx/nexora-revenue-`  
Preparation branch: `feature/oci-always-free-migration`  
Base: `release/readiness-hardening` at `04225202920bdbfc5bbc9a1ff7fd84434452313f`.

Current source observations:
- `Dockerfile.api` uses `python:3.12-slim`, a multi-architecture base image, but Python dependencies and native wheels still require an ARM64 build/test.
- `compose.local-full.yaml` adds PostgreSQL 16 and local database credentials.
- `compose.proxy.yaml` keeps Nginx published only on `127.0.0.1:8080`, and sets CRM, Twilio, Graph mail, and GitHub webhook integrations to false.
- Existing Azure Bicep is not reusable as OCI infrastructure; it is an Azure-specific bootstrap skeleton and requires pre-existing networking, registry, database, and other components.
- The current local Docker Compose stack is the source application to migrate, not a cloud-ready deployment manifest.

### Required ARM64 validation before any cloud deployment

1. Build the API image for `linux/arm64` using Docker Buildx.
2. Run the image locally under ARM64 emulation or on a separately authorized ARM64 test runner.
3. Confirm all dependencies install without unsupported binary wheels or native-library assumptions.
4. Run migrations, role bootstrap, unit tests, database integration tests, and API health checks against PostgreSQL 16.
5. Run the dashboard/proxy smoke tests and verify the proxy remains private.
6. Scan the resulting image and dependency lock/metadata for vulnerabilities.
7. Record the immutable image digest and source commit used for any future release.

Do not assume x86_64-only images or prebuilt extensions will run on Ampere A1.

## OCI tenancy setup gates

The account owner must complete OCI signup and identity/payment verification directly with Oracle. Do not share payment details, passwords, MFA codes, API signing keys, or OCI auth tokens in chat.

Before any resource creation, record and review:
- tenancy OCID and home region (keep OCIDs out of public logs);
- whether the account is Free Tier and whether the tenancy remains eligible for Always Free resources;
- available A1 capacity and the exact Always Free label/quota shown in the Console;
- selected region: Toronto or Montreal;
- compartment and IAM policy design;
- available boot/block volume quota and object storage quota;
- egress/public IPv4/network pricing and any service-specific charges;
- OCI budget/usage notifications, recognizing alerts are not hard spending stops;
- whether the user is being asked to upgrade to Pay As You Go (do not upgrade as part of this plan).

If A1 capacity is unavailable, stop. Do not substitute a paid shape or region automatically. The local Docker deployment remains the fallback.

## Security baseline

- SSH key authentication only; disable password SSH after verifying key access.
- Restrict SSH ingress to the owner's current trusted IP range; do not use `0.0.0.0/0` for SSH.
- Keep PostgreSQL bound to the Docker internal network only.
- Keep NEXORA's Nginx proxy bound to loopback; access through an SSH tunnel.
- Enable unattended security updates and a host firewall with default-deny inbound policy.
- Use a non-root container user, read-only filesystems where supported, dropped Linux capabilities, and no-new-privileges, preserving the existing Compose hardening.
- Store secrets outside the repository, readable only by the deployment account/root; rotate any credentials that may have been exposed previously.
- Encrypt backups and test restore before relying on them.
- Log administrative actions and deployment revisions; avoid collecting unnecessary personal data.
- Keep CRM API, Twilio, Graph mail, GitHub webhook, autonomous external communications, and any public-facing endpoints disabled.
- Do not run an autonomous decision scheduler against live external inputs until its authorization, retry, replay, and human-approval gates are tested.

## Cost controls

Target: **C$0/month recurring OCI infrastructure charges**, using only resources explicitly marked Always Free and staying within their quotas. The existing C$100/month authorization is a ceiling, not permission to consume it.

- Never create a resource unless the Console labels it Always Free and its quota impact is understood.
- Do not use paid load balancers, managed databases, Container Instances, OKE, paid logging tiers, paid support, reserved public IPs, or trial-only capacity in this phase.
- Do not upgrade the tenancy to Pay As You Go.
- Configure usage/cost notifications if available, but do not treat them as a spending cap.
- Check usage and invoices weekly during initial operation.
- If a required feature is not available within Always Free quotas, leave it disabled and return for approval; do not silently select a paid substitute.
- AI model API usage, email, telephony, domain registration, and any third-party services are separate costs and remain disabled/unapproved unless separately authorized.

## Migration runbook (not yet executed)

### Phase 0 — Prepare (current phase)
- [x] Select OCI Always Free as target.
- [x] Confirm no cloud provisioning is authorized.
- [x] Inspect repository Dockerfile and Compose architecture.
- [x] Identify existing integrations that must remain disabled.
- [ ] Reconnect the owner's Windows development PC and validate the exact working-tree state.
- [ ] Build/test ARM64 images and run the complete local test suite.
- [ ] Prepare an OCI cloud-init/host bootstrap script and a separate Compose overlay only after ARM64 validation.
- [ ] Review the security and backup plan.

### Phase 1 — Account readiness (owner action; no provisioning by this plan)
- [ ] Owner creates/validates OCI Free Tier tenancy through Oracle.
- [ ] Owner selects Toronto or Montreal as the Canadian home region.
- [ ] Confirm A1 and storage quotas and Always Free eligibility.
- [ ] Review terms, identity verification, and any card authorization directly with Oracle.
- [ ] Confirm the tenancy remains Free Tier; no Pay As You Go upgrade.

### Phase 2 — Deployment preview (requires separate approval)
- [ ] Generate Terraform plan or OCI CLI dry-run/inspection using the selected region and tenancy.
- [ ] Verify every planned resource is Always Free and within quota.
- [ ] Confirm no paid fallback, paid image registry, managed database, or paid load balancer is present.
- [ ] Review ingress rules, SSH source IP, data paths, backups, and secret handling.
- [ ] Obtain explicit approval to provision the listed Always Free resources.

### Phase 3 — Provision and deploy (requires separate approval)
- [ ] Create only the approved VCN, subnet, security rules, and A1 VM in the Canadian home region.
- [ ] Install Docker and host security baseline.
- [ ] Transfer source via approved Git checkout; build `linux/arm64` images on the VM or publish a verified multi-arch image.
- [ ] Restore an encrypted, verified database backup or initialize a clean internal database; never copy local secrets.
- [ ] Start Compose with external integrations disabled and proxy not publicly exposed.
- [ ] Run health, migration, role-permission, audit, backup, and restore checks.
- [ ] Verify remote owner access through SSH tunnel.
- [ ] Record resource identifiers, image digests, source SHA, and test results securely.

### Phase 4 — Operational acceptance (requires explicit acceptance)
- [ ] Confirm daily backup completion and successful restore drill.
- [ ] Confirm host patching, disk alerts, CPU/memory monitoring, and access logging.
- [ ] Confirm no public dashboard/API/DB ingress.
- [ ] Confirm monthly usage remains inside Always Free allowances.
- [ ] Owner accepts single-node availability and recovery limitations.
- [ ] Any public ingress, custom domain, Entra SSO, AI API, voice, email, or customer data requires separate design and approval.

## Rollback

- Keep the existing local NEXORA deployment as the authoritative fallback until cloud acceptance.
- Take a verified database backup before any migration cutover.
- Do not decommission the local environment or delete local database volumes during migration.
- If ARM64 compatibility, free-tier eligibility, capacity, security, or cost checks fail, stop deployment and continue locally.
- To roll back after an approved deployment, stop the cloud Compose stack, preserve an encrypted final database backup, revoke any temporary SSH access, and return operations to the local environment.

## Acceptance criteria

Migration is considered prepared—not deployed—when:
- the ARM64 build and test suite pass;
- a reviewable OCI resource plan contains only confirmed Always Free resources;
- all integrations remain disabled;
- no public application ingress is present;
- backup and restore procedures are tested;
- the owner has approved the exact resource list and provisioning step.

**Current result: OCI migration preparation documented. No OCI resources have been provisioned.**
