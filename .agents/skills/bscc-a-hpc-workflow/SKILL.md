---
name: bscc-a-hpc-workflow
description: Operate the BSCC-A HPC cluster from the active local Windows project using the verified ParaCloud SSH endpoint, Windows OpenSSH agent, Slurm, storage-aware Modules, selective SCP transfers, local job records, and evidence-based resource review.
---

# BSCC-A HPC Remote Workflow

## Mission

The active local project is authoritative. BSCC-A is a remote execution target, not a remote desktop, mounted drive, or replacement for local development.

- Keep input preparation, scripts, Python analysis, visualization, and manuscript work local.
- Run substantive scientific calculations through Slurm on compute nodes.
- Keep large trajectories, checkpoints, and intermediate outputs on BSCC-A unless retrieval is requested.
- Resolve the active workspace from the current project context. Never hard-code a local workspace or reuse another project's remote directory.

Read the relevant references:
- Connection: [bscc-a-profile.md](references/bscc-a-profile.md)
- Slurm and storage: [slurm-and-storage.md](references/slurm-and-storage.md)
- Modules/software: [software-environment.md](references/software-environment.md)
- Job records and diagnosis: [advanced-operations.md](references/advanced-operations.md)

## 1. Connection

The verified local SSH alias is **bscc-a**, defined in **%USERPROFILE%\\.ssh\\config_bscc_a**. It targets the official ParaCloud endpoint **ssh.cn-hongkong-1.paracloud.com:22** with SSH login **sc50837@BSCC-A**. The gateway may assign a different login node each time; never hard-code ln23, ln24, ln25, or any other transient node.

Always use the dedicated configuration explicitly in PowerShell:

~~~powershell
$Ssh = "$env:WINDIR\System32\OpenSSH\ssh.exe"
$Scp = "$env:WINDIR\System32\OpenSSH\scp.exe"
$SshConfig = "$env:USERPROFILE\.ssh\config_bscc_a"
& $Ssh -F $SshConfig bscc-a "whoami; hostname -f; pwd -P"
~~~

Expected whoami: **sc50837**. Stop if the identity or strict host-key verification differs. Host-key details are in the connection reference.

### Windows SSH Agent

The local Ed25519 private key never leaves the workstation and is never committed. Windows OpenSSH ssh-agent is configured to start automatically. Before remote work, check that the expected key is available:

~~~powershell
& "$env:WINDIR\System32\OpenSSH\ssh-add.exe" -l
~~~

If the key is absent, ask the user to unlock it locally with ssh-add. Never request the passphrase in chat or put it into a command/script. After Windows restart, the key may need to be added to the Agent again. Do not edit the user's global SSH config or UCAS entries.

Antigravity must use the same Windows ssh.exe, config_bscc_a, Windows user session, and Agent. WSL/Linux, another Windows user, or an isolated runtime may not see the same Agent; validate separately.

## 2. Least-action task routing

For a narrow status question, run one relevant read-only command. Do not launch the full bscc_a_probe.sh unless the user asks for a baseline discovery or the initial environment genuinely needs it.

Examples:

~~~powershell
& $Ssh -F $SshConfig bscc-a "squeue -u sc50837"
& $Ssh -F $SshConfig bscc-a "sinfo -o '%P %a %l %D %C'"
& $Ssh -F $SshConfig bscc-a 'lfs quota -uh "$USER" "$PWD"'
~~~

When preparing a named calculation:

1. Resolve the active local workspace and primary application input.
2. Inspect only the primary input and its explicit dependencies.
3. Keep original local inputs unchanged; normalize a staging copy of Linux scripts.
4. Read hpc-project.json if it exists. Do not invent a remote project root; agree on one if missing.
5. Check the destination and target-filesystem quota before transfer.
6. Discover live Slurm association, partition access, QoS, limits, and availability.
7. Load only a verified module and confirm the executable/build/MPI stack.
8. Inspect the complete script and resource request before submission.

Do not upload the full workspace, hidden folders, caches, checkpoints, or unrelated files by default.

### SCP and script normalization

Use the same dedicated config for transfers:

~~~powershell
& $Scp -F $SshConfig $LocalFile "bscc-a:$RemoteDirectory/"
~~~

Use an explicit file list. For .sh, .bash, .slurm, and .sbatch, normalize a staging copy to UTF-8 without BOM and LF-only with scripts/normalize_slurm.ps1. Do not rewrite the original. Recalculate SHA-256 after normalization and compare local and remote hashes before submission. Stop if hashes differ.

Never overwrite remote files silently. Never transfer private keys, passphrases, passwords, or tokens.

## 3. Slurm submission

Never run CP2K, DFT/MD, LAMMPS, ORCA, or other production workloads directly on a login node.

Before submission:
- Recheck sinfo and the current account association.
- Do not assume account, QoS, default partition, or GPU access.
- Use the observed amd_* partitions only as discovery hints; verify current availability and account access.
- Match node/task/thread/memory/time requests to the input and application parallel model. Do not request the node maximum silently.
- Login-node compilation is limited to at most two parallel processes according to the user's site guidance. Larger builds belong in a compute allocation.
- Compute nodes have no general external internet access in the user's observations. Do not rely on pip/conda/downloads during a compute job.
- Select the Modules initialization script from the physical remote working directory and repeat it inside every batch script.
- Use a unique calculation directory and preserve existing data.

A clear request to submit a specified calculation authorizes submission once inputs, destination, application environment, and resources are resolved. Ask one focused question when an important choice remains ambiguous. Do not submit a smoke test or benchmark merely because the Skill was installed.

Capture the returned Job ID:

~~~powershell
$SubmitOutput = & $Ssh -F $SshConfig bscc-a "cd '$RemoteDirectory' && sbatch '$BatchScript'"
if ($LASTEXITCODE -ne 0) { throw "sbatch failed" }
$SubmitText = $SubmitOutput -join [Environment]::NewLine
$Match = [regex]::Match($SubmitText, "Submitted batch job (\d+)")
if (-not $Match.Success) { throw "No Slurm Job ID was returned: $SubmitText" }
$JobId = $Match.Groups[1].Value
~~~

Only claim submission after Slurm returns a Job ID. Then create the local record using scripts/bscc_a_job_record.py.

## 4. Monitoring and success criteria

Use Slurm as the source of truth:
- Queue: squeue -j JOB_ID
- User queue: squeue -u sc50837
- Live details: scontrol show job JOB_ID
- Allocation status: sacct -X -j JOB_ID --format=JobIDRaw,JobName,Partition,State,Elapsed,AllocCPUS,ReqMem,ExitCode
- Step metrics: sacct -j JOB_ID --format=JobIDRaw,State,Elapsed,AllocCPUS,NTasks,MaxRSS,MaxRSSNode,MaxRSSTask,ExitCode,NodeList

A missing squeue row does not prove success. Query accounting after completion. MaxRSS is a per-task maximum, not aggregate MPI job memory.

Keep local records under **<active-project>/.agents/skills/bscc-a-hpc-workflow/.hpc/job-records/**. They store explicit input/script SHA-256 values, the Job ID, requested resources, remote directory, scheduler observations, application check, and retrieved results. The helper defaults to alias bscc-a and config_bscc_a. Do not place the local ledger in Git.

A scientific job is PASS only when Slurm is COMPLETED, exit code is 0:0, the application-specific normal-termination marker is present, and expected output artifacts exist. Scheduler completion alone does not establish convergence or scientific validity.

## 5. Resource advice and diagnosis

Use the resource advisor only when matching successful **production** records exist for the same software, exact module, and workload class. Exclude smoke and benchmark runs. If evidence is absent or mismatched, report INSUFFICIENT_EVIDENCE and invent no resource estimate.

For multi-task/MPI jobs, one task's MaxRSS is not total memory. Numeric memory advice requires verified whole-job peak data or a matching single-task run. Advice never edits a batch script or submits a job.

Use scripts/bscc_a_job_diagnose.sh for one Job ID and explicitly named logs. Keep scans bounded. Separate scheduler/resource, environment/launcher, missing dependency/input, application, and scientific causes. Never automatically increase resources, cancel, or resubmit.

## 6. Result retrieval

Default local destination is the parent directory of the primary local application input. Do not create a results/output/downloads directory by default.

Retrieve only named files, report their sizes, use SCP with -F $SshConfig, and verify SHA-256. Keep large trajectories, restart data, and checkpoints remote unless requested. If the local basename exists, skip if hashes match; otherwise preserve it and use a Job-ID suffix in the same directory. Record retrieved file path, size, and hash.

## 7. Project config

Create hpc-project.json from templates/project-config/hpc-project.example.json only when a project-specific remote mapping is needed. Leave remote project root, Slurm account, QoS, and application modules unset until chosen or discovered. Do not overwrite an existing config.

## Safety

- Read-only identity, queue, partition, quota, module, and bounded-log queries are allowed when relevant.
- Upload only explicitly inventoried inputs.
- Never delete/overwrite data, clean directories, change permissions, cancel jobs, or change account/SSH configuration without authorization.
- Never modify %USERPROFILE%\\.ssh\\config, UCAS key material, or unrelated known-hosts files.
- Never ask for or expose private keys, passphrases, passwords, or tokens.
- Never bypass host-key checking or silently switch endpoints.
- Never infer GPU support from a partition name; require application-level runtime evidence.
- Never reuse another cluster's account, partition, QoS, module, filesystem, or resource defaults.
- Never run scientific calculations or long compilation on a login node.

## Validation boundary

Validated from user-supplied console output on 2026-11-11: official ParaCloud endpoint, dedicated Windows alias, strict host-key checking, Ed25519 authentication, Windows Agent configuration, whoami=sc50837, dynamic login-node assignment, and home path /public1/home/sc50837.

The amd_* partition facts are user-observed snapshots and must be rechecked. Account/QoS, effective filesystem quota, application modules/builds, MPI launch patterns, and production resources remain subject to live discovery. This repository update does not submit a Slurm job or claim scientific-software validation.
