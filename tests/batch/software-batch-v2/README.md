# BSCC-A software tests: fan-out Slurm submission (v2, historical run)

## Why this replaces the previous runner

The first all-in-one allocation failed before reaching the applications. The common cause was shell strict mode: set -u made the BSCC Modules initialization abort on its optional PAMENV variable. Gaussian also needs g16root set before its profile is sourced. The nine FAIL records from Job 12475257 therefore do not show that nine applications are broken.

This version follows the user's previously successful directory-dispatch pattern:

~~~bash
for dir in */; do
    cd "$dir"
    sbatch sub.sh
    cd ..
done
~~~

The dispatcher runs on the login node and only invokes sbatch. Every application is a separate Slurm job with its own working directory, module environment, resource request, stdout/stderr, and result marker. No application is run on the login node.

## Hard path boundary

The entire remote bundle, generated files, scratch, logs, and outputs stay below:

~~~text
/public1/home/<effective-ssh-user>/wcl/.hpc/software-batch-v2/
~~~

No project file is created beside wcl. The previous v1 directory and Job 12475257 logs are retained unchanged for diagnosis.

## Recorded execution (2026-11-12)

This bundle was uploaded once, SHA-256 verified, passed remote `bash -n` checks for all 11 scripts, and submitted once. The run produced these nine jobs:

| Software | Job ID | Slurm state | Exit | App marker / interpretation |
|---|---:|---|---|---|
| CP2K 2025.1 | 12476272 | COMPLETED | 0:0 | PASS; H2 calculation completed |
| CP2K 2025.2 | 12476273 | COMPLETED | 0:0 | PASS; H2 calculation completed |
| DeePMD import | 12476274 | FAILED | 1:0 | FAIL; module loaded but its configured Python 3 interpreter was absent |
| Gaussian 16 | 12476275 | COMPLETED | 0:0 | PASS; normal termination |
| GROMACS | 12476276 | FAILED | 127:0 | FAIL; selected 2019.4 module had an unresolved FFTW shared library |
| LAMMPS | 12476277 | COMPLETED | 0:0 | PASS; LJ run and data output completed |
| ORCA 5.0.1 | 12476278 | COMPLETED | 0:0 | PASS; normal termination |
| PLUMED 2.5.4 | 12476279 | FAILED | 1:0 | FAIL; `plumed --version` is not a valid option |
| Quantum ESPRESSO | 12476280 | COMPLETED | 0:0 | PASS; help/runtime check only, no SCF calculation |

Follow-up evidence: `gromacs/2022.2-oneAPI.2022.1` loads, its `gmx_mpi` executable has no missing shared libraries, and `gmx_mpi --version` succeeds. For PLUMED, `plumed info --version` is the valid command and returns 2.5. These follow-up checks do not retroactively convert the original Slurm jobs into PASS, and neither a full GROMACS MD nor corrected PLUMED Slurm smoke has yet been recorded.

The DeePMD administrator confirmed there is no public module for the needed setup; a private account-level environment is deferred until the user needs it.

**Do not rerun this bundle.** The remote submission lock, `submission.tsv`, logs and outputs are historical records. Keep this v2 directory unchanged on BSCC-A.

## Job matrix

| Subdirectory | Software / check | Slurm request |
|---|---|---|
| cp2k-2025.1 | CP2K 2025.1; H2 PBE single point using the known 64-rank mpirun layout | 1 node, 64 tasks, 16 GB, 15 min |
| cp2k-2025.2 | CP2K 2025.2; same H2 input and 64-rank layout | 1 node, 64 tasks, 16 GB, 15 min |
| orca-5.0.1 | ORCA 5.0.1; H2 HF/STO-3G | 1 task, 4 GB, 10 min |
| lammps | Newest loadable lammps module with a recognized lmp executable; 256-atom LJ, 10 steps | 1 task, 2 GB, 5 min |
| gromacs | Newest loadable gromacs module with gmx/gmx_mpi; 256-atom argon, 10 MD steps | 1 task, 2 GB, 8 min |
| qe-runtime | Newest loadable qe module; pw.x help/runtime check only | 1 task, 2 GB, 5 min |
| deepmd-import | deepmd-kit/r0.11-fenggl; Python import or dp version check | 1 task, 4 GB, 5 min |
| plumed | plumed/2.5.4-intel17-cjj; standalone CLI version | 1 task, 1 GB, 5 min |
| gaussian16 | Existing Gaussian 16; H2 HF/STO-3G | 1 task, 2 GB, 10 min |

The two CP2K runs deliberately preserve the known 64-task, one-node layout. The other tests requested one task, but the observed `select/linear` plus `OverSubscribe=NO` policy accounted each one-task job as a 64-CPU node allocation. This made the nine-job fan-out more expensive than necessary. Memory is explicitly requested for every child job; the v1 job inherited a 240455M request and this package avoids that implicit request.

QE is runtime-only because no pseudopotential has been supplied. DeePMD is import/runtime-only because no model has been supplied. Neither is reported as a production calculation test. The standalone PLUMED CLI test is separate from CP2K's compiled PLUMED2 support.

## Shell rules

- Never add set -u to a BSCC job script; the site's Modules init references optional PAMENV.
- Modules are initialized independently in each child job.
- Gaussian sets and exports g16root before sourcing bsd/g16.profile.
- Gaussian scratch, TMPDIR, application output, and Slurm logs are under this test tree.
- A missing optional module/executable prints SMOKE_RESULT=SKIP and exits 0. A real test error fails only its own job and prints SMOKE_RESULT=FAIL.
- Each real calculation must emit its application normal-termination marker and output artifact. Slurm COMPLETED by itself is not enough.

## Historical deployment procedure (reference only; do not repeat)

First synchronize this repository:

~~~powershell
Set-Location "F:\cp2k practical\BeiLong_HPC"
git status --short
git pull --ff-only origin main
~~~

Then upload the whole bundle once. The remote destination must not already exist; this preserves previous test runs.

~~~powershell
$ErrorActionPreference = "Stop"
$Repo = "F:\cp2k practical\BeiLong_HPC"
$LocalBundle = Join-Path $Repo "tests\batch\software-batch-v2"
$SshExe = "$env:WINDIR\System32\OpenSSH\ssh.exe"
$ScpExe = "$env:WINDIR\System32\OpenSSH\scp.exe"
$SshConfig = Join-Path $env:USERPROFILE ".ssh\config_bscc_a"
$RemoteParent = "/public1/home/<effective-ssh-user>/wcl/.hpc"
$RemoteBundle = "$RemoteParent/software-batch-v2"

$Setup = @'
set -eu
WCL=/public1/home/<effective-ssh-user>/wcl
[ -d "$WCL" ] || exit 10
[ ! -L "$WCL/.hpc" ] || exit 11
mkdir -p "$WCL/.hpc"
[ ! -e "$WCL/.hpc/software-batch-v2" ] || {
    echo "Remote v2 directory already exists; refusing to overwrite."
    exit 20
}
'@

$Setup | & $SshExe -F $SshConfig -o BatchMode=yes bscc-a bash -s
if ($LASTEXITCODE -ne 0) { throw "Remote path preflight failed." }

& $ScpExe -F $SshConfig -r $LocalBundle "bscc-a:$RemoteParent/"
if ($LASTEXITCODE -ne 0) { throw "Bundle SCP failed." }

# Build a local SHA-256 manifest, then verify every transferred file remotely.
$ManifestPath = Join-Path $env:TEMP "bscc-a-software-batch-v2.sha256"
$ManifestLines = foreach ($File in (Get-ChildItem -LiteralPath $LocalBundle -File -Recurse | Sort-Object FullName)) {
    $Relative = $File.FullName.Substring($LocalBundle.Length + 1).Replace("\", "/")
    $FileHash = (Get-FileHash -LiteralPath $File.FullName -Algorithm SHA256).Hash.ToLower()
    "$FileHash  $Relative"
}
[System.IO.File]::WriteAllText($ManifestPath, (($ManifestLines -join "`n") + "`n"), [System.Text.Encoding]::ASCII)

& $ScpExe -F $SshConfig $ManifestPath "bscc-a:$RemoteBundle/SHA256SUMS"
if ($LASTEXITCODE -ne 0) { throw "Manifest upload failed." }

& $SshExe -F $SshConfig -o BatchMode=yes bscc-a "cd '$RemoteBundle' && sha256sum -c SHA256SUMS"
if ($LASTEXITCODE -ne 0) { throw "Remote file checksum verification failed." }

$SyntaxCheck = @'
set -eu
BASE=/public1/home/<effective-ssh-user>/wcl/.hpc/software-batch-v2
cd "$BASE"
LINK=$(find . -type l -print -quit)
if [ -n "$LINK" ]; then echo "Unexpected symlink: $LINK"; exit 31; fi
COUNT=0
for f in submit-all.sh collect-results.sh */sub.sh; do
    [ -f "$f" ] || continue
    bash -n "$f"
    echo "BASH_SYNTAX=PASS $f"
    COUNT=$((COUNT + 1))
done
[ "$COUNT" -eq 11 ]
echo "SCRIPT_COUNT=$COUNT"
'@

$SyntaxCheck | & $SshExe -F $SshConfig -o BatchMode=yes bscc-a bash -s
if ($LASTEXITCODE -ne 0) { throw "Remote syntax check or script count failed." }
~~~

## Historical submission procedure (already completed; do not repeat)

Check current queue and partition status immediately before dispatch:

~~~powershell
& $SshExe -F $SshConfig bscc-a "squeue -u <effective-ssh-user>; sinfo -p amd_256 -o '%P %a %l %D %C'"
~~~

The dispatcher runs no calculation on the login node. It enters each application directory and runs sbatch sub.sh, just like the user's existing launcher:

~~~powershell
& $SshExe -F $SshConfig -o BatchMode=yes bscc-a "bash /public1/home/<effective-ssh-user>/wcl/.hpc/software-batch-v2/submit-all.sh"
~~~

The dispatcher creates a submission lock and submission.tsv before sending the first job. It refuses a second run. If SSH disconnects during a partial submission, inspect:

~~~bash
cat /public1/home/<effective-ssh-user>/wcl/.hpc/software-batch-v2/.submission.lock/state
cat /public1/home/<effective-ssh-user>/wcl/.hpc/software-batch-v2/submission.tsv
squeue -u <effective-ssh-user>
~~~

Do not rerun the dispatcher after an ambiguous or partial response.

## Historical result collection procedure

The submission table records one Job ID per software. Use the included collector:

~~~powershell
& $SshExe -F $SshConfig -o BatchMode=yes bscc-a "bash /public1/home/<effective-ssh-user>/wcl/.hpc/software-batch-v2/collect-results.sh"
~~~

Each child directory contains its Slurm stdout/stderr and application-specific files. A child is usable only when its marker says SMOKE_RESULT=PASS and Slurm reports COMPLETED with ExitCode 0:0. Preserve all run directories and logs; do not clean them automatically.
