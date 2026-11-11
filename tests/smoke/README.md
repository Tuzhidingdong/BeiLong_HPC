# BSCC-A transfer and Slurm smoke test

This optional test validates only the local-to-cluster transfer path, checksum verification, a minimal Slurm allocation, a one-task command, bounded log inspection, and retrieval of a small log. It does not validate CP2K or another scientific application.

**This test has not yet been submitted.** Do not run it as an automatic part of installing or updating the Skill. Submission requires an explicit user request and live confirmation of partition/account access.

## Preconditions

1. The dedicated Windows SSH alias works without a passphrase prompt while the expected key is loaded in the Windows SSH Agent.
2. The identity check through the dedicated config returns sc50837.
3. The target remote test directory is agreed and is on a filesystem with sufficient quota.
4. The selected module-init file for that filesystem is readable. The included template currently supports the confirmed /public1 mapping only.
5. Live sinfo and account-association output confirm that the selected partition is valid for this account. amd_test is a short-test candidate with a user-observed 30-minute cap, not a guaranteed entitlement.
6. The user explicitly asks to submit the smoke test.

## 1. Prepare local test files

Run from the cloned BeiLong_HPC repository:

~~~powershell
$LocalTest = Join-Path $env:TEMP ("bscc-a-smoke-" + (Get-Date -Format "yyyyMMdd-HHmmss"))
New-Item -ItemType Directory -Path $LocalTest -Force | Out-Null
Copy-Item ".\tests\smoke\payload.txt" $LocalTest
Copy-Item ".\.agents\skills\bscc-a-hpc-workflow\templates\slurm\bscc-a-smoke.slurm" $LocalTest
& ".\.agents\skills\bscc-a-hpc-workflow\scripts\normalize_slurm.ps1" -Path (Join-Path $LocalTest "bscc-a-smoke.slurm")
~~~

The staging copy is normalized; repository and original user files are not modified.

## 2. Verify the SSH path and identify the remote filesystem

~~~powershell
$Ssh = "$env:WINDIR\System32\OpenSSH\ssh.exe"
$Scp = "$env:WINDIR\System32\OpenSSH\scp.exe"
$SshConfig = "$env:USERPROFILE\.ssh\config_bscc_a"
& $Ssh -F $SshConfig bscc-a "whoami; hostname -f; pwd -P"
~~~

Expected whoami is sc50837. The login node name may change.

Agree on a unique test directory with the user. The example below is only a proposed location; verify the actual project root and quota before creating it:

~~~powershell
$Stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$RemoteTest = "/public1/home/sc50837/bscc-a-smoke-$Stamp"
& $Ssh -F $SshConfig bscc-a "mkdir '$RemoteTest'"
if ($LASTEXITCODE -ne 0) { throw "Could not create the agreed remote test directory" }
~~~

Do not reuse an existing directory. Do not clean it up automatically.

## 3. Upload the explicit files

~~~powershell
& $Scp -F $SshConfig (Join-Path $LocalTest "payload.txt") (Join-Path $LocalTest "bscc-a-smoke.slurm") "bscc-a:$RemoteTest/"
if ($LASTEXITCODE -ne 0) { throw "SCP upload failed" }
~~~

## 4. Verify SHA-256 before submission

~~~powershell
Get-FileHash (Join-Path $LocalTest "payload.txt") -Algorithm SHA256
Get-FileHash (Join-Path $LocalTest "bscc-a-smoke.slurm") -Algorithm SHA256
& $Ssh -F $SshConfig bscc-a "cd '$RemoteTest' && sha256sum payload.txt bscc-a-smoke.slurm"
~~~

Compare all hashes. Stop if any digest differs.

## 5. Submit only with a live-verified partition

Inspect the complete staged script. Add no default account or QoS. If live discovery confirms the account requires a specific account or partition, pass only those observed values to sbatch. Example command shape:

~~~powershell
$Submit = & $Ssh -F $SshConfig bscc-a "cd '$RemoteTest' && sbatch --partition=LIVE_VERIFIED_PARTITION bscc-a-smoke.slurm"
if ($LASTEXITCODE -ne 0) { throw "sbatch failed" }
$Submit
~~~

Replace the placeholder only with a partition confirmed for this account immediately before submission. Add --account only if live association output or administrator guidance requires it. Parse and record the returned Job ID; do not treat command execution without a Job ID as submission success.

## 6. Monitor and verify

~~~powershell
& $Ssh -F $SshConfig bscc-a "squeue -j JOB_ID"
& $Ssh -F $SshConfig bscc-a "sacct -X -j JOB_ID --format=JobIDRaw,State,Elapsed,ExitCode"
& $Ssh -F $SshConfig bscc-a "tail -n 50 '$RemoteTest/slurm-JOB_ID.out'"
~~~

Replace JOB_ID with the returned numeric ID. A smoke PASS requires:
- uploaded files have matching SHA-256 values;
- Slurm reports COMPLETED and exit code 0:0;
- the log contains BSCC_A_SMOKE_OK;
- a retrieved log is readable and hash-verified.

Keep the remote test directory for inspection. No automatic cleanup is performed. This test does not validate scientific software, performance, MPI scaling, GPU support, or scientific convergence.
