# BeiLong_HPC native callable interface

## Purpose and ownership

The local executable `.agents/skills/bscc-a-hpc-workflow/scripts/bscc_a_interface.py` is the direct machine-callable boundary for the installed BeiLong Skill.

Production invocation is:

`Computation--pipeline → local BeiLong CLI → this repository's BSCC-A workflow → Slurm`

Pipeline does not invoke OpenCode, Antigravity or a chat Agent. Pipeline does not own SSH/SCP, remote paths, script rendering, Slurm submission/polling, job records, unknown-submit recovery or result retrieval. The callable delegates the BeiLong lifecycle to this repository and uses the existing `bscc_a_job_record.py` machinery; it does not create a second scheduler ledger.

The shared outer envelope is `pipeline-hpc-call/1.0.0`, coordinated with Computation--pipeline Issue #295 and UCAS_hpc Issue #1. All machine-specific connection settings and resource profiles stay in the active local installed Skill directory.

## Invocation

Configure the executable as an argv array containing the local Python executable and the absolute path to the installed script. The caller appends the operation and request-file arguments. Use `shell=False`; never concatenate a shell command string.

```powershell
$Python = (Get-Command python -ErrorAction Stop).Source
$Interface = Join-Path (Get-Location) ".agents\skills\bscc-a-hpc-workflow\scripts\bscc_a_interface.py"

& $Python $Interface capabilities
& $Python $Interface preflight --request "$RequestFile"
& $Python $Interface validate_input --request "$RequestFile"
```

For every operation except `capabilities`, supply `--request PATH` (or `--request -` to read JSON from stdin). Each invocation writes exactly one JSON response object to stdout. Diagnostics go to stderr. The request may contain local input paths; callers must use a private temporary request file and must not log or publish its contents.

Exit codes:

| Code | Meaning |
|---:|---|
| 0 | Operation returned a structured success or typed policy response |
| 2 | Invalid request, schema, or unsupported operation |
| 3 | Policy or authorization block |
| 4 | Remote SSH/SCP/Slurm query or transfer failure |
| 5 | Submission outcome unknown; call `reconcile` only |
| 6 | Unexpected local/internal failure |

A nonzero exit is still accompanied by one structured JSON response, except when Python cannot start the CLI at all. A structured `BLOCKED`/`UNAVAILABLE` response exits 3, `FAILED` exits 4, and `SUBMISSION_UNKNOWN` exits 5; callers must inspect the typed state and diagnostics in the JSON body.

## Operations

| Operation | Behavior and side effects | Scheduler submission |
|---|---|---:|
| `capabilities` | Reports interface/workflow revision, supported operations and authorization limitations | Never |
| `preflight` | Read-only workstation/SSH identity and fixed BSCC-A workspace check; does not create records or transfer files | Never |
| `validate_input` | CP2K-only: hash-checks the exact local CP2K deck and dependency manifest, stages them into a private disposable directory, loads the configured CP2K module, captures `--version`, executable SHA-256 and `--check -i` result, then confirms the disposable directory was removed; cleanup failure blocks validation | Never |
| `prepare` | Validates immutable package and current partition policy; renders the Slurm script from the BeiLong-local profile; stages only listed inputs, dependencies and generated script with SHA-256 verification; writes a preparation intent into the existing job-record directory | Never |
| `submit` | Rechecks staged bytes and selected partition policy, then verifies the pre-existing local USER_SUPPLIED authorization record and validation report against their exact digests, package/operation, case, input/dependency bytes, selected engine executable identity, backend and resource profile. It works without a TTY; missing, stale or mismatched evidence is blocked before remote access or `sbatch`. | Only with verified local receipt |
| `status` | Synchronizes the existing BeiLong job record using the existing helper; checks scheduler and application evidence | Never |
| `reconcile` | Searches only the exact opaque Slurm comment for the invocation; zero/multiple matches never trigger a new submission | Never |
| `collect` | Retrieves only selected declared outputs after application success; rechecks remote and local SHA-256, refuses overwrites, retains the opaque output reference and returns a revalidated same-workstation `local_path` for each downloaded regular non-symlink file | Never |

The `validate_input` implementation does not create a durable job record or a Slurm script. Its temporary directory is unique, mode 700 and constrained below the BeiLong temporary-workspace namespace. Cleanup targets only that exact directory and must confirm that it no longer exists; cleanup failure returns a typed failure instead of a `VALIDATED` receipt. CP2K `--check` is an input syntax check; it is not a calculation or evidence of scientific convergence. See the [CP2K command-line documentation](https://doxygen.cp2k.org/df/d94/cp2k_8F_source.html).


### Parent-process example

A local parent process uses an argv list and parses the one JSON object. It never shells through a command string:

```python
import json
import subprocess
import sys
from pathlib import Path

project = Path("<active-project>")
cli = project / ".agents" / "skills" / "bscc-a-hpc-workflow" / "scripts" / "bscc_a_interface.py"

def call(operation: str, request_file: Path | None = None) -> dict:
    argv = [sys.executable, str(cli), operation]
    if request_file is not None:
        argv.extend(["--request", str(request_file)])
    completed = subprocess.run(
        argv, shell=False, capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=180, check=False,
    )
    receipt = json.loads(completed.stdout)
    # Inspect receipt["state"] and receipt["diagnostics"] before proceeding.
    return receipt

caps = call("capabilities")
print(caps["state"], caps["capabilities"]["supported_operations"])
# prepare_request.json / status_request.json are private local request files.
prepared = call("prepare", Path("prepare_request.json"))
print(prepared["state"], prepared["prepared_reference"])
# A later status call supplies the opaque BeiLong job/prepared reference.
status = call("status", Path("status_request.json"))
print(status["state"], status["job_reference"])
```

For `submit`, preserve the subprocess exit code and response. A timeout or exit code 5 is `SUBMISSION_UNKNOWN`; call `reconcile` with the same invocation/idempotency key and prepared reference, never `submit` again. In the current v1 release, `submit` always fails closed because the existing Skill has no machine-verifiable authorization-receipt API. If a future receipt-verification adapter is added, any lost submit response must still be reconciled with the same invocation/idempotency key; never retry `submit` blindly.

## Multi-engine request contract and dispatch

The callable supports three engine identifiers:

| \`engine_name\` | Allowed \`calculation_operation\` values |
|---|---|
| \`cp2k\` | \`cp2k.energy\`, \`cp2k.geo_opt\`, \`cp2k.vibrational_analysis\` |
| \`orca\` | \`orca.sp\`, \`orca.opt\`, \`orca.freq\` |
| \`lammps\` | \`lammps.minimize\`, \`lammps.nvt\`, \`lammps.npt\` |

Both the request envelope and \`package\` accept an optional \`engine_name\` with enum values \`cp2k\`, \`orca\`, and \`lammps\`. If both are present they must be equal, and every declared value must match the prefix of \`package.calculation_operation\`. Any mismatch returns a typed \`BLOCKED\` response before local configuration is loaded or a remote command is attempted. For backward compatibility, requests that omit both declarations infer the engine from the operation prefix; existing CP2K requests and their canonical package digest projection are unchanged. The engine declaration is not a replacement for \`calculation_operation\`.

The request schema permits all three engines, but the actual profile remains backend-owned. The local resource profile's \`software\` must exactly match the selected engine and its \`module\` must be supplied explicitly by the owner. The sanitized example records the measured BSCC-A LAMMPS build identity and package capabilities as evidence; it is not a runnable resource profile and contains no account, partition, host or private path.

### ORCA

ORCA uses the checked-in \`.agents/skills/bscc-a-hpc-workflow/templates/slurm/bscc-a-orca.slurm\` template. At batch runtime the script resolves \`ORCA_EXE="$(which orca)"\`, rejects a non-absolute result, and invokes that path directly. It does not use \`mpirun\` or \`srun\`: ORCA's MPI process layout is owned by the \`%pal nprocs\` block in the input deck. The private ORCA profile may set an optional \`prerequisite_modules\` string list; each item must match the safe module identifier syntax, and the template runs these \`module load\` commands in list order after Modules initialization and before loading the ORCA \`module\`. This permits an explicit \`mpi/openmpi/4.1.1\` prerequisite before \`orca/5.0.1\` without allowing shell metacharacters, whitespace, line breaks or duplicate entries. The \`validate_input\` CLI operation remains CP2K-specific; ORCA syntax/runtime acceptance must be supplied by engine-specific validation evidence.

### LAMMPS

LAMMPS uses \`.agents/skills/bscc-a-hpc-workflow/templates/slurm/bscc-a-lammps.slurm\`. The primary input filename must be exactly \`in.lammps\`. Its private profile must explicitly set \`software: "lammps"\`, the owner-approved \`module\`, the executable name, \`mpi_launcher: "srun"\` or \`"mpirun"\`, and a non-empty \`supported_packages\` list. Every LAMMPS request must declare a non-empty \`package.required_packages\` list. The callable fails closed with \`EXIT_BLOCKED\` and structured error codes when either declaration is missing, malformed, or contains a package not compiled into the selected profile; it never falls back to CP2K. The request requirements are bound into the backend manifest.

BSCC-A measured profile evidence: module `lammps/openmpi/7Aug19-g++-Leicc`, executable `lmp_mpi`, version `7 Aug 2019`. That build supports `MANYBODY`, `MOLECULE`, and `KSPACE`. It does **not** support `REAXFF`, `EXTRA-PAIR`, `ML-IAP`, or `ML-MACE`. A request for any unsupported package is rejected before preparation/submission. The sanitized example records this build evidence but deliberately omits site-specific partition/resource settings.

Example package fragment:

```json
{
  "required_packages": ["MANYBODY", "MOLECULE", "KSPACE"]
}
```

File-backed sidecars referenced by \`read_data\`, \`read_restart\`, \`include\`, and recognized file-style \`pair_coeff\` commands must be declared in \`package.dependencies[]\`. Each dependency carries a local path and lowercase SHA-256; the backend verifies regular non-symlink files, exact bytes, and a safe relative package path before staging. Absolute paths, parent traversal, shell-expanded paths, undeclared sidecars, and digest mismatches fail closed. The sidecar path is resolved relative to the primary \`in.lammps\` directory, matching the batch script's working directory. The dependency scanner joins physical lines ending with LAMMPS's `&` continuation marker before inspecting command arguments, so a continued `pair_coeff` command cannot hide its potential filename (see the [LAMMPS input parser rules](https://docs.lammps.org/latest/Commands_parse.html)). It also requires declared SHA-256 dependencies for `read_dump`, every dump file named by `rerun`, `molecule` templates, `variable file`/`atomfile` inputs, and `plugin load` libraries. These file references are also inspected in `if` command branches. It recursively scans each declared `include` script (nested includes are supported by LAMMPS), while using the primary deck's working directory as the relative-path base. Literal `jump` input scripts are also required as hashed dependencies and scanned recursively; `jump SELF` is cycle-safe. Commands embedded in `if` branches are scanned conservatively across all branches, since preflight cannot evaluate run-time conditions. The validator blocks all `shell` and `python` commands, plus Python-style variables, because LAMMPS can use them to invoke arbitrary external commands or Python code with unbounded file access (see the [LAMMPS shell command](https://docs.lammps.org/shell.html) and [Python command](https://docs.lammps.org/python.html) documentation). It also rejects `%`-pattern file paths: these name processor-partitioned file sets rather than one literal package artifact. `shell cd` is therefore covered by the broader shell-command block.

### Submission authorization

The existing CP2K authorization flow is unchanged. For ORCA/LAMMPS, a persisted USER_SUPPLIED validation report must carry the corresponding engine-specific version and executable identity fields (for example, \`orca_version\`, \`orca_executable_path\`, \`orca_executable_sha256\`, and the matching binding \`orca_executable\`; equivalent \`lammps_*\` fields for LAMMPS). Missing, stale, or inconsistent engine evidence remains a fail-closed authorization block. The callable does not infer production module versions from smoke-test output. The legacy `backend_existing_user_authorization` shortcut remains CP2K-only; ORCA and LAMMPS must use the persisted USER_SUPPLIED validation-report path so their engine version and executable identity are checked.

## Request envelope

The full machine-readable shape is in `schemas/pipeline-hpc-call-1.0.0.request.schema.json`.

Required common fields are:

- `contract_id = "pipeline-hpc-call"`
- `contract_version = "1.0.0"`
- `backend_id = "beilong"`
- `operation`
- Stable `invocation_id` and `idempotency_key` for lifecycle operations
- `pipeline_reference` containing the opaque project/workflow/task/stage references
- For package operations, `package_sha256` and `package`; `engine_name` may be declared at the envelope level, inside `package`, at both levels, or omitted for legacy prefix inference
- For submit, an `authorization` object bound to the exact package digest and operation
- For later operations, the opaque `backend_job_reference` or `prepared_reference` returned by BeiLong

### Package input and dependency descriptors

Each `package.inputs[]` descriptor contains a local path, SHA-256, role, and (where assigned) Artifact ID and format. Each `package.dependencies[]` descriptor contains the dependency reference, SHA-256, role, relative name and local path.

The local paths are passed only between local processes on the same workstation. The BeiLong executable verifies every file is a regular non-symlink file, recalculates its SHA-256 and byte size, preserves its relative directory layout under a newly allocated opaque remote run directory, and verifies the remotely staged bytes. Pipeline does not send a Slurm script, SSH alias/config, cluster path, partition/account/QoS/GRES, or arbitrary Slurm directives. It may attach only the bounded `package.resource_overrides` resource-reduction hints documented below; BeiLong resolves all effective values from its local profile.

The requested output list contains output identifiers. The local BeiLong resource profile maps each allowed identifier to its remote relative path, Artifact format and role.

### Controlled resource reductions

A calculation package may optionally include:

```json
{
  "resource_overrides": {
    "ntasks": 8,
    "cpus_per_task": 1,
    "memory": "16G"
  }
}
```

The request schema is a strict whitelist: only `ntasks`, `cpus_per_task` and `memory` are accepted. Each requested value may stay at or below the matching value in the selected local profile; values above that ceiling are blocked. Memory is compared after normalizing Slurm K/M/G/T/P units. Empty objects are harmless; unknown keys such as `partition`, `nodes`, `account`, `qos`, `gres`, SSH settings or paths are rejected. Resource overrides are not accepted for `validate_input`.

A local resource profile may declare an optional positive integer `max_cores_per_node` (for example, `64` only when that partition's node type is locally verified to have 64 cores). When present, BeiLong rejects any allocation where:

```text
ntasks × cpus_per_task > nodes × max_cores_per_node
```

When that optional cap is absent, positive-integer resource fields are still required, and the rendered script must export `OMP_NUM_THREADS` to exactly `cpus_per_task`. The script always pins `OPENBLAS_NUM_THREADS`, `MKL_NUM_THREADS` and `BLIS_NUM_THREADS` to `1`. These limits are validated both during resource normalization and again against the final batch script before staging/submission.

The override hint does not alter Pipeline's immutable package digest projection. The effective profile, including the reduced resource values, is hashed into the BeiLong backend manifest and is therefore bound to prepare/submit idempotency checks. It cannot change SSH routing, partition, node count, account, QoS, GRES, module, executable or launch command.

### Canonical immutable package digest

The package digest must match the exact calculation used by Pipeline's `package_identity()`. It is SHA-256 over UTF-8 canonical JSON (sorted object keys, compact separators, `ensure_ascii=False`), using this projection:

```json
{
  "calculation_operation": "cp2k.geo_opt",
  "resource_profile": "beilong-cpu-approved",
  "requested_outputs": ["cp2k_output", "optimized_structure"],
  "inputs": [
    {
      "artifact_id": "artifact-id",
      "sha256": "64 lowercase hex",
      "format_id": "cp2k_input",
      "role": "primary_input"
    }
  ],
  "dependencies": [
    {
      "reference": "sha256:...",
      "sha256": "64 lowercase hex",
      "format_id": null,
      "role": "dependency:basis",
      "name": "BASIS_MOLOPT"
    }
  ]
}
```

The input and dependency arrays retain their supplied order. Only `requested_outputs` is sorted. Do not add local paths, file sizes, generated scripts, backend profile contents or connection settings to this shared digest. BeiLong independently verifies the local file bytes and binds its private resource-profile/script manifest in the existing preparation intent.

For `validate_input`, Pipeline sets `calculation_operation = "cp2k.validate_input"` and sends the exact input deck plus all resolved dependencies. The selected backend profile ID remains the same local profile identifier; the BeiLong-local profile must also declare the expected CP2K version.

## Local BeiLong configuration

Copy `templates/project-config/callable-config.example.json` into the ignored active-project file:

`<project>/.agents/skills/bscc-a-hpc-workflow/.hpc/callable-config.json`

This file is local-only. `.hpc/.gitignore` excludes it and the generated `callable-scripts/` directory. Never commit SSH configuration, credentials, local paths, account/QoS values or machine-specific resource profiles.

A CP2K validation-capable profile must include locally approved values for:

```json
{
  "software": "cp2k",
  "module": "cp2k/<owner-approved-version>",
  "executable": "cp2k.psmp",
  "expected_cp2k_version": "<owner-approved-version>"
}
```

Every calculation-capable engine profile additionally defines owner-approved Slurm resources (`partition`, `nodes`, `ntasks`, `cpus_per_task`, `memory`, `time`, and optional `account`, `qos`, `gres`), `application_check`, and allowed `outputs`. CP2K profiles use a single-line `launch_command_template`; ORCA and LAMMPS use their checked-in engine templates and require only the engine-specific local fields described above. The `time` field is optional: omission, `null`, an empty string, or `"UNLIMITED"` (case-insensitive) means no `#SBATCH --time` directive. This is allowed only when the live partition reports `MaxTime=UNLIMITED`; finite `MaxTime` fails closed and requires an explicit finite `time` within the partition limit. The allocation then ends naturally when the program exits.

Example launch template:

`"{executable} -i {input} -o {stdout}"`

Allowed placeholders are `{executable}`, `{input}`, `{stdout}`, `{ntasks}` and `{cpus_per_task}`. The generated script always uses exactly `#SBATCH --job-name=wcl`, generic scheduler log names under the private `wcl/hpc/logs/` directory, the approved resource profile, the verified Modules initialization and `umask 077`. The caller never supplies the batch script or raw Slurm parameters.

The example configuration deliberately contains no guessed production values.

## Response envelope and states

The full response schema is in `schemas/pipeline-hpc-call-1.0.0.response.schema.json`. The response contains the contract/backend identity, operation, invocation ID, typed state, interface/workflow revision, package/input digests, opaque prepared/job/job-record references, typed diagnostics and selected output descriptors. It never echoes SSH config, backend user/account/QoS, remote paths, script contents or the raw job record. The `collect` response is the deliberate exception for local handoff: it includes the same-workstation `local_path` of each already-downloaded output, after verifying that the path is a regular non-symlink file and that its bytes match the exact returned SHA-256. Treat that locator as private local process data; do not log or publish it.

Supported states are:

`READY`, `PREPARED`, `VALIDATED`, `SUBMITTED`, `QUEUED`, `RUNNING`, `SUBMISSION_UNKNOWN`, `COMPLETED`, `FAILED`, `BLOCKED`, `UNAVAILABLE`.

A successful `validate_input` returns `VALIDATED` with:

- `validation.cp2k_version`
- `validation.cp2k_version_evidence`
- `validation.cp2k_executable_path` — a logical `module://` reference, not a machine path
- `validation.cp2k_executable_sha256`
- `validation.cp2k_check_status = "passed"`
- `validation.cp2k_check_output`

A scheduler-only COMPLETED state is not application success. The existing job record must also verify zero scheduler exit, the application normal-termination marker and expected outputs.

### Existing USER_SUPPLIED authorization receipt

For Pipeline USER_SUPPLIED calculations, `submit` now requires the existing persisted authorization record and validation report created by Pipeline's explicit exact-package confirmation flow. The caller supplies private local references to those two files plus the package root, parent package digest, selected case ID, deck/dependency digests, runtime-config digest, backend ID and resource-profile ID. The backend independently checks the authorization-record digest, binding digest, report digest, READY status, parent package/report binding, selected case/run type, exact submitted input/dependency bytes, selected engine executable identity, backend and resource binding before it writes a submission intent or invokes `sbatch`.

This reuses the existing Pipeline USER_SUPPLIED confirmation record; it does not create another approval mechanism. The record itself explicitly describes its actor as a declared local identity that is **not cryptographically authenticated**. The backend verifies the persisted record and its exact bindings; it does not claim a digital signature or independently authenticate the human actor. A bare approval string, boolean or TTY phrase remains insufficient. Missing, stale or mismatched evidence blocks submission before any remote mutation.

### Idempotency and unknown submission

The idempotency key is hashed and used to create an intent under the existing BeiLong `.hpc/job-records/` directory. A local lock serializes concurrent requests. Reusing an idempotency key for a different package/profile is rejected.

Immediately before the one permitted `sbatch` call, the intent is persisted as `SUBMISSION_UNKNOWN`. A timeout, lost response or malformed scheduler receipt remains unknown. A repeated submit is blocked; the caller must invoke `reconcile`. Reconciliation uses the exact opaque Slurm comment only. Zero matches stays unknown; multiple matches are blocked for manual review; exactly one match is attached to the existing BeiLong job record. Reconciliation never submits.

### Output handoff

`collect` preserves the opaque `beilong-output:` reference for stable backend identity and additionally returns `local_path` for each output that has been downloaded to the workstation. Before exposing the locator, the response builder rejects symlinks/non-files and recomputes the local bytes' SHA-256 and byte size against the stored receipt. Pipeline must independently open the returned local file, reject symlinks/non-regular files, recompute SHA-256, and only then register the Data_analysis Artifact. The absolute locator is intended only for the local parent/child process boundary; it must not be copied into logs, public diagnostics, commits or remote requests.

## Tests and acceptance

`tests/unit/test_bscc_a_interface.py` uses synthetic files and mocked SSH/SCP responses only. Linux and Windows CI must not connect to BSCC-A, stage real scientific inputs, query a live scheduler, call `sbatch` or perform a calculation.

The local Windows acceptance must use the actually installed Skill revision and its private local callable profile. Verify `capabilities`, no-package `preflight`, read-only `validate_input` and a user-approved safe workflow separately. The existing Pipeline Issue #225 calculation packages/run are outside this task and must not be inspected, reconciled, submitted or modified here.
