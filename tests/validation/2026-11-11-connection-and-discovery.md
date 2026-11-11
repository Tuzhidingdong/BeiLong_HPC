# Connection and initial discovery validation — 2026-11-11

## Scope

This report records user-supplied Windows PowerShell and remote-shell output from the successful BSCC-A connection setup. It validates the SSH identity/route and a subset of the login environment. It does not claim SCP, Slurm submission, or scientific application validation.

## Connection evidence

| Check | Result | Evidence |
|---|---|---|
| Official entry point | PASS | ssh.cn-hongkong-1.paracloud.com:22 from the ParaCloud/BSCC console |
| Dedicated config | PASS | %USERPROFILE%\.ssh\config_bscc_a |
| Alias | PASS | ssh -F config_bscc_a bscc-a entered BSCC-A |
| Host key | PASS | SHA256:UsQxLMhhInxyp2gEfcYBUMBiJP2Pcfp+4LliI03orZ0 matched dedicated known-hosts identity |
| Client Ed25519 key pair | PASS | Local private/public pair matched; fingerprint SHA256:4K7mFKtsjD0fNO3pfMUW4mr9KdBzydESphwSTBHAnzI |
| Server authorized key | PASS | The matching ED25519 fingerprint appeared in the sc50837 authorized_keys file |
| SSH authentication | PASS | SSH reported publickey authentication |
| Windows SSH Agent | PASS | ssh-agent configured Automatic/Running; local key added after entering passphrase locally |
| Linux account | PASS | whoami returned sc50837 |
| Dynamic login node | PASS | Successful sessions included ln23 and ln25; no fixed node is assumed |
| Home directory | PASS | /public1/home/sc50837 observed |

The original global %USERPROFILE%\.ssh\config, the separate UCAS key, and UCAS configuration were not modified as part of this BSCC-specific setup. The dedicated BSCC config and known-hosts file are isolated from those entries.

## Live environment observations

| Item | Observation | Interpretation |
|---|---|---|
| Module init | /public1/soft/modules/module.sh | Confirmed path for /public1 |
| Storage quota | 500 GB nominal/default reported | Recheck with lfs quota on the exact project filesystem |
| Partitions | amd_256, amd_512, amd_1T, amd_2T, amd_test, amd_16core, amd_fast | User-observed names/configuration; recheck live before use |
| amd_test | 30-minute maximum wall time reported | Short-test candidate only; account access still needs live confirmation |
| Login-node compilation | Maximum two parallel processes reported | Keep compilation bounded |
| Compute-node internet | No general external internet access reported | Do not plan compute-node downloads |
| Proxy | Login-node proxy reported available | Follow site rules; do not run heavy work on login nodes |

Partition resource descriptions and current availability are snapshots. This report does not establish the user's Slurm account/QoS association.

## Not yet validated

| Capability | Status |
|---|---|
| SCP upload/download and cross-endpoint SHA-256 check | NOT TESTED |
| Effective quota on a selected project filesystem | NOT RECORDED |
| Slurm account and QoS association | MUST DISCOVER |
| Slurm account permission for each partition | MUST DISCOVER |
| Slurm smoke-job submission | NOT SUBMITTED |
| Scientific software module inventory | NOT FULLY DISCOVERED |
| mpi/oneAPI/2022.1 application/runtime suitability | CANDIDATE ONLY |
| CP2K/ORCA/QE/LAMMPS or other application launch | NOT TESTED |
| MPI scaling or production performance | NOT TESTED |
| GPU application usage | NOT TESTED |

## Acceptance boundary

The interactive SSH connection path is validated. The next operational acceptance stage is targeted read-only discovery from the chosen remote project filesystem, followed by SCP verification and a minimal Slurm smoke test only after the user authorizes it and live Slurm association checks confirm eligibility.

No computational job was submitted in this validation.
