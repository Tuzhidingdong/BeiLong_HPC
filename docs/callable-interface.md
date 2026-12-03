# BeiLong_HPC callable interface

## Purpose

The local executable `.agents/skills/bscc-a-hpc-workflow/scripts/bscc_a_interface.py` is the machine-callable boundary for the existing BeiLong Skill. Pipeline calls the local executable directly; it does not invoke OpenCode/Agent runtime and does not reproduce the backend workflow. It delegates local job-record creation/synchronization to `bscc_a_job_record.py`.

The outer envelope is `pipeline-hpc-call/1.0.0`, coordinated with Pipeline #295 and UCAS_hpc #1. BeiLong_HPC owns all BSCC-A connection, path, upload, Slurm, reconciliation and collection details.

## Invocation

Configure Pipeline with an argv array containing the local Python executable and the absolute path to the installed script. Never concatenate a shell command string.

```powershell
$Python = (Get-Command python -ErrorAction Stop).Source
$Interface = "<active-project>/.agents/skills/bscc-a-hpc-workflow/scripts/bscc_a_interface.py"
& $Python $Interface capabilities
& $Python $Interface preflight --request "<private-request.json>"
```

Every non-capabilities operation accepts one private JSON request file through `--request PATH` (or `--request -` for stdin). One JSON response object is written to stdout; diagnostics go to stderr. Do not log or publish the full request because it may contain local input paths.

Supported operations: `capabilities`, `preflight`, `prepare`, `submit`, `status`, `reconcile`, `collect`.

## Shared request contract

See `schemas/pipeline-hpc-call-1.0.0.request.schema.json`.

- `contract_id` / `contract_version`: `pipeline-hpc-call` / `1.0.0`
- `backend_id`: `beilong`
- `operation`: one supported operation
- `invocation_id` and `idempotency_key`: stable opaque identifiers
- `pipeline_reference`: project run, workflow run, task and stage references
- `package`: immutable package ID and digest, calculation operation, backend-owned resource-profile ID, explicit inputs and requested outputs
- `authorization`: for submit, the existing authorization reference bound to the exact package digest and calculation operation
- `backend_job_reference`: opaque BeiLong reference returned by the interface for status/reconcile/collect
- `backend_local.project_root`: local project root, never returned in responses

### BeiLong-specific fields

Each `package.inputs[]` entry requires `local_path` and `backend_remote_path` in addition to shared artifact ID/digest/format/role. `backend_remote_path` is relative to the newly allocated opaque run directory. Exactly one input has role `primary_input` and exactly one has role `batch_script`. Dependencies must be explicitly listed.

Each `package.requested_outputs[]` entry has a `backend_remote_path`. Optional `package.backend_options` contains `software`, exact `module`, `workload_class`, `purpose`, and `application_check` (stdout path, success marker, expected outputs).

### Canonical package digest

SHA-256 is calculated over UTF-8 canonical JSON (sorted object keys, compact separators, no ASCII escaping) for this projection. Input and output arrays are sorted by artifact ID:

```json
{
  "contract_id":"pipeline-hpc-call",
  "contract_version":"1.0.0",
  "backend_id":"beilong",
  "package_id":"...",
  "calculation_operation":"...",
  "resource_profile":"approved-profile-id",
  "inputs":[{"artifact_id":"...","sha256":"...","format_id":"...","role":"...","backend_remote_path":"..."}],
  "requested_outputs":[{"artifact_id":"...","format_id":"...","role":"...","backend_remote_path":"..."}]
}
```

The backend recomputes this digest and rejects mismatches. It separately recomputes each local file's SHA-256/size and verifies remote staged bytes before submission.

## Local configuration

Copy `templates/project-config/callable-config.example.json` into the active project's ignored local path:

`<project>/.agents/skills/bscc-a-hpc-workflow/.hpc/callable-config.json`

Populate `resource_profiles` only with locally approved profiles: positive `nodes`, `ntasks`, `cpus_per_task`, finite `memory` and `time`, and optional `account`, `qos`, `gres`. The request carries the profile ID only. The example has no default profiles; no cluster settings are guessed. Pipeline cannot override the dedicated SSH executable/config or backend connection settings.

## Operation semantics

| Operation | Side effects | Result |
|---|---|---|
| capabilities | None | READY; reports operations and authorization limitations |
| preflight | Read-only SSH identity, fixed workspace and selected partition/time-limit checks; local package validation | READY or typed blocker |
| prepare | Allocates opaque private run directory, selectively uploads listed inputs with SHA-256 checks, writes an intent into the existing BeiLong job-record directory; never calls sbatch | PREPARED |
| submit | Rechecks staged digests and live partition policy; requires digest-bound authorization and local interactive TTY confirmation; writes SUBMISSION_UNKNOWN before one sbatch call | SUBMITTED or SUBMISSION_UNKNOWN/BLOCKED |
| status | Existing BeiLong job-record sync helper plus application marker/output checks | QUEUED/RUNNING/COMPLETED/FAILED/BLOCKED |
| reconcile | Read-only exact opaque Slurm comment lookup through squeue/sacct; never calls sbatch | Unknown until exactly one Job ID is recovered |
| collect | Only after application PASS; retrieves requested outputs, verifies SHA-256, refuses overwrite, records result metadata in the existing job record | COMPLETED with output Artifact references |

### Authorization gate

The current Skill does not expose a machine-verifiable authorization-token API. The interface therefore requires the request to carry all three authorization fields and an operator at the local terminal to type:

`SUBMIT <exact-package-sha256>`

A JSON boolean or arbitrary reference is not proof of user presence. A headless Pipeline submit is deliberately denied until an authoritative approval provider/contract is available. This preserves explicit authorization rather than weakening it to make automation appear successful.

### Idempotency and uncertain submission

The idempotency key is hashed and stored with the immutable package digest in the existing BeiLong job-record directory. A local lock serializes concurrent calls. Repeated prepare returns the existing prepared/job record; reusing a key for a different package/profile is rejected.

Immediately before the submission boundary, the intent is persisted as `SUBMISSION_UNKNOWN`. A lost response, timeout or malformed sbatch result leaves it unknown. Repeating submit is blocked. The caller must call `reconcile` with the opaque prepared/record reference. Reconciliation matches only the exact opaque Slurm comment: zero matches stays unknown; multiple matches are blocked for manual review. No blind resubmission path exists.

## Response and states

See `schemas/pipeline-hpc-call-1.0.0.response.schema.json`. The response contains no SSH config, backend username, account/QoS, local/remote paths, script content or raw job record.

States: `READY`, `PREPARED`, `SUBMITTED`, `QUEUED`, `RUNNING`, `SUBMISSION_UNKNOWN`, `COMPLETED`, `FAILED`, `BLOCKED`, `UNAVAILABLE`. Scheduler COMPLETED alone is not application COMPLETED: normal termination marker and expected output checks must pass.

## Exit codes

| Code | Meaning |
|---:|---|
| 0 | Successful operation |
| 2 | Invalid request/schema/unsupported operation |
| 3 | Policy or authorization block |
| 4 | Remote SSH/SCP/Slurm query or transfer failure |
| 5 | Submission outcome unknown; reconcile only |
| 6 | Unexpected local/internal failure |

## Validation boundary

`tests/unit/test_bscc_a_interface.py` is offline. CI must never connect to BSCC-A, stage private files, poll real jobs or submit calculations. Native Windows acceptance with the installed Skill and local configuration remains required before Pipeline enables this backend for production.
