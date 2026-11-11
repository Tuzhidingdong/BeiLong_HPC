# BSCC-A one-submission software smoke matrix

This bundle replaces a sequence of separate manual software probes with one Slurm allocation that runs isolated, short checks for the commonly used applications observed in the owner's BSCC-A environment.

## Hard remote path boundary

All bundle files, generated inputs, scratch, logs, results, and summaries must remain below:

~~~text
/public1/home/sc50837/wcl
~~~

Do not clone this repository into /public1/home/sc50837, and do not place test files beside wcl. The runner checks that the job working directory is exactly the allowed root before creating anything.

## Included checks

| Software | Test | Evidence produced |
|---|---|---|
| CP2K 2025.1 | Uses the known cp2k/2025.1-gcc-openmpi-openblas-plumed stack; 64-rank MPI startup check plus a 4-rank H2 PBE energy calculation | CP2K version, energy output, PROGRAM ENDED AT |
| CP2K 2025.2 | 4-rank H2 PBE energy calculation | Version, energy output, normal termination |
| ORCA 5.0.1 | H2 HF/STO-3G single point | ORCA TERMINATED NORMALLY |
| LAMMPS | Discovers the newest loadable lammps/* module; 256-atom LJ run for 10 steps | LAMMPS log and generated data file |
| GROMACS | Discovers the newest loadable gromacs/* module; 256-atom argon run for 10 steps | grompp, mdrun, final coordinate file |
| Quantum ESPRESSO | Discovers the newest loadable qe/* module and runs the pw.x help/runtime path | Executable/runtime evidence only; no SCF without a supplied pseudopotential |
| DeePMD-kit | Loads the observed deepmd-kit/r0.11-fenggl module and imports deepmd | Python package import; no model inference without a model |
| PLUMED | Loads the observed plumed/2.5.4-intel17-cjj module and runs plumed --version | Standalone CLI version |
| Gaussian 16 | Uses g16 on PATH, then wcl/apps/g16/g16, then the already observed $HOME/apps/g16/g16; H2 HF/STO-3G single point | Normal termination of Gaussian |

Applications run in isolated subshells, each with a fresh Modules environment. One failed application does not prevent the remaining checks from running.

A SKIP means the exact module or executable was unavailable. A FAIL means an available test path failed. The overall Slurm job exits nonzero when any case fails. Runtime-only checks are explicitly distinguished from real calculations.

## Resource request and launch pattern

The Slurm header deliberately follows the owner's previously successful pattern:

~~~bash
#SBATCH -p amd_256
#SBATCH -N 1
#SBATCH -n 64
#SBATCH -J wcl-sw-smoke
~~~

It adds a 20-minute wall-time ceiling. CP2K 2025.1 performs a 64-rank MPI startup check, then runs the tiny H2 calculation on four ranks to avoid wasting 64 ranks on a two-atom system. The remaining calculations are deliberately single-rank/single-thread smoke tests inside the same 1-node allocation. No multi-node behavior or production performance is claimed.

The script does not invent an account or QoS directive; the live user association supplies the site's defaults. Recheck partition/account availability before submitting.

## Sync and submit from Windows PowerShell

Set $Repo to the local clone of Tuzhidingdong/BeiLong_HPC. First synchronize the local checkout (inspect local changes before pulling):

~~~powershell
Set-Location $Repo
git status --short
git pull --ff-only origin main
~~~

Then use the dedicated SSH config:

~~~powershell
$ErrorActionPreference = "Stop"
$SshExe = "$env:WINDIR\System32\OpenSSH\ssh.exe"
$ScpExe = "$env:WINDIR\System32\OpenSSH\scp.exe"
$SshConfig = Join-Path $env:USERPROFILE ".ssh\config_bscc_a"
$Repo = "F:\cp2k practical\BeiLong_HPC"

& $SshExe -F $SshConfig bscc-a "mkdir -p /public1/home/sc50837/wcl/.hpc/batch-smoke /public1/home/sc50837/wcl/.hpc/validation"
if ($LASTEXITCODE -ne 0) { throw "Remote directory preparation failed." }
$RemoteScript = "/public1/home/sc50837/wcl/.hpc/batch-smoke/run-batch-smoke.slurm"
$Exists = & $SshExe -F $SshConfig -o BatchMode=yes bscc-a "test -e '$RemoteScript' && echo EXISTS || echo ABSENT"
if ($Exists -match "EXISTS") { throw "Remote test script already exists; inspect it before replacing." }

& $ScpExe -F $SshConfig "$Repo\tests\batch\run-batch-smoke.slurm" "bscc-a:/public1/home/sc50837/wcl/.hpc/batch-smoke/run-batch-smoke.slurm"
if ($LASTEXITCODE -ne 0) { throw "SCP upload failed." }

& $SshExe -F $SshConfig bscc-a "bash -n '$RemoteScript'"
if ($LASTEXITCODE -ne 0) { throw "Remote bash syntax check failed; do not submit." }
~~~

The upload is one selected script file, not a recursive project transfer. Verify its SHA-256 on both ends before submission:

~~~powershell
$LocalHash = (Get-FileHash -LiteralPath "$Repo\tests\batch\run-batch-smoke.slurm" -Algorithm SHA256).Hash.ToLower()
$RemoteHash = & $SshExe -F $SshConfig -o BatchMode=yes bscc-a "sha256sum /public1/home/sc50837/wcl/.hpc/batch-smoke/run-batch-smoke.slurm | cut -c1-64"
if ($LocalHash -ne $RemoteHash.Trim().ToLower()) { throw "SHA-256 mismatch; do not submit." }
Write-Host "SHA-256 verified: $LocalHash"
~~~

Before submission, inspect current queue/capacity and confirm the uploaded script:

~~~powershell
& $SshExe -F $SshConfig bscc-a "cd /public1/home/sc50837/wcl && pwd -P && squeue -u sc50837 && sinfo -p amd_256 -o '%P %a %l %D %C' && sed -n '1,45p' .hpc/batch-smoke/run-batch-smoke.slurm"
~~~

Submit exactly once:

~~~powershell
& $SshExe -F $SshConfig bscc-a "cd /public1/home/sc50837/wcl && sbatch .hpc/batch-smoke/run-batch-smoke.slurm"
~~~

Do not submit if the directory/hash checks fail or if the resource request is not acceptable. Capture the returned Job ID.

## Results and evidence

Everything is written below:

~~~text
/public1/home/sc50837/wcl/.hpc/validation/
├── batch-JOBID.out
├── batch-JOBID.err
└── software-smoke-JOBID/
    ├── inputs/
    ├── logs/
    ├── results/
    └── summary.tsv
~~~

Monitor the job:

~~~bash
squeue -j JOBID
sacct -X -j JOBID --format=JobIDRaw,JobName,Partition,State,Elapsed,AllocCPUS,ReqMem,ExitCode
~~~

A software is marked fully smoke-tested only when:
- the Slurm allocation is COMPLETED with ExitCode=0:0;
- that application's case is PASS;
- the relevant normal-termination marker and expected output artifact exist.

SKIP is not success. QE and DeePMD are runtime/import-only checks in this bundle. The bundle does not test QE SCF (no pseudopotential supplied), DeePMD inference (no model supplied), PLUMED integration inside CP2K, multi-node MPI, GPUs, or production-scale performance.

Never overwrite or remove existing project files. Each run gets a unique job-ID directory.