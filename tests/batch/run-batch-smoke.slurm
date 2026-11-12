#!/bin/bash
#SBATCH -p amd_256
#SBATCH -N 1
#SBATCH -n 64
#SBATCH -J wcl-sw-smoke
#SBATCH -t 00:20:00
#SBATCH --chdir=/public1/home/sc50837/wcl
#SBATCH -o .hpc/validation/batch-%j.out
#SBATCH -e .hpc/validation/batch-%j.err

# One-allocation BSCC-A software smoke matrix.
# Every generated file is constrained to /public1/home/sc50837/wcl.

set -u
umask 077

ROOT=/public1/home/sc50837/wcl
MODULE_INIT=/public1/soft/modules/module.sh
JOB_ID=$SLURM_JOB_ID
RUN_DIR=$ROOT/.hpc/validation/software-smoke-$JOB_ID
INPUT_DIR=$RUN_DIR/inputs
LOG_DIR=$RUN_DIR/logs
RESULT_DIR=$RUN_DIR/results
SUMMARY=$RUN_DIR/summary.tsv

fail_boundary() {
    echo "FATAL: remote workspace boundary check failed." >&2
    echo "Allowed root: $ROOT" >&2
    echo "Current path: $(pwd -P)" >&2
    exit 90
}

[ -d "$ROOT" ] || fail_boundary
[ "$(pwd -P)" = "$ROOT" ] || fail_boundary
for guarded_path in "$ROOT/.hpc" "$ROOT/.hpc/batch-smoke" "$ROOT/.hpc/validation"; do
    [ ! -L "$guarded_path" ] || fail_boundary
done
case "$RUN_DIR" in
    "$ROOT"/*) ;;
    *) fail_boundary ;;
esac

if [ -e "$RUN_DIR" ]; then
    echo "FATAL: run directory already exists; refusing to overwrite: $RUN_DIR" >&2
    exit 91
fi

mkdir -p "$INPUT_DIR" "$LOG_DIR" "$RESULT_DIR" "$RUN_DIR/tmp" "$RUN_DIR/cache"
export TMPDIR=$RUN_DIR/tmp
export TEMP=$RUN_DIR/tmp
export TMP=$RUN_DIR/tmp
export XDG_CACHE_HOME=$RUN_DIR/cache
export PYTHONDONTWRITEBYTECODE=1
export OMP_NUM_THREADS=1

printf 'test\tstatus\tdetails\n' > "$SUMMARY"

init_modules() {
    [ -r "$MODULE_INIT" ] || return 1
    source "$MODULE_INIT" || return 1
    module purge >/dev/null 2>&1 || true
    return 0
}

record_result() {
    printf '%s\t%s\t%s\n' "$1" "$2" "$3" >> "$SUMMARY"
    printf '%-22s %-8s %s\n' "$1" "$2" "$3"
}

run_case() {
    name=$1
    shift
    if ( "$@" ) > "$LOG_DIR/$name.log" 2>&1; then
        record_result "$name" PASS "see logs/$name.log"
    else
        rc=$?
        if [ "$rc" -eq 77 ]; then
            record_result "$name" SKIP "software/module/input prerequisite unavailable; see logs/$name.log"
        else
            record_result "$name" FAIL "exit=$rc; see logs/$name.log"
        fi
    fi
}

find_and_load_module() {
    family=$1
    candidates=$(module -t avail "$family" 2>&1 | tr '[:space:]' '\n' | grep -E "^$family/" | sort -Vr -u)
    [ -n "$candidates" ] || return 77
    while IFS= read -r candidate; do
        [ -n "$candidate" ] || continue
        if module load "$candidate" >/dev/null 2>&1; then
            SELECTED_MODULE=$candidate
            return 0
        fi
        module purge >/dev/null 2>&1 || true
    done <<EOF
$candidates
EOF
    return 1
}

write_inputs() {
    cat > "$INPUT_DIR/cp2k-h2.inp" <<'EOF'
&GLOBAL
  PROJECT H2_SMOKE
  RUN_TYPE ENERGY
  PRINT_LEVEL LOW
&END GLOBAL
&FORCE_EVAL
  METHOD QUICKSTEP
  &DFT
    BASIS_SET_FILE_NAME BASIS_MOLOPT
    POTENTIAL_FILE_NAME GTH_POTENTIALS
    &MGRID
      CUTOFF 300
      REL_CUTOFF 40
    &END MGRID
    &QS
      EPS_DEFAULT 1.0E-12
    &END QS
    &SCF
      EPS_SCF 1.0E-6
      MAX_SCF 40
      &OT
        MINIMIZER DIIS
      &END OT
    &END SCF
    &XC
      &XC_FUNCTIONAL PBE
      &END XC_FUNCTIONAL
    &END XC
  &END DFT
  &SUBSYS
    &CELL
      ABC 8.0 8.0 8.0
      PERIODIC NONE
    &END CELL
    &COORD
      H 0.0 0.0 0.0
      H 0.0 0.0 0.74
    &END COORD
    &KIND H
      ELEMENT H
      BASIS_SET DZVP-MOLOPT-SR-GTH
      POTENTIAL GTH-PBE-q1
    &END KIND
  &END SUBSYS
&END FORCE_EVAL
EOF

    cat > "$INPUT_DIR/orca-h2.inp" <<'EOF'
! HF STO-3G TightSCF
%pal
  nprocs 1
end
* xyz 0 1
H 0.0 0.0 0.0
H 0.0 0.0 0.74
*
EOF

    cat > "$INPUT_DIR/lammps.in" <<'EOF'
units lj
dimension 3
boundary p p p
atom_style atomic
lattice fcc 0.8442
region box block 0 4 0 4 0 4
create_box 1 box
create_atoms 1 box
mass 1 1.0
pair_style lj/cut 2.5
pair_coeff 1 1 1.0 1.0 2.5
neighbor 0.3 bin
neigh_modify delay 0 every 1 check yes
thermo 5
thermo_style custom step atoms temp pe etotal
velocity all create 1.44 87287 loop geom
fix integrator all nve
run 10
write_data lammps-smoke.data
EOF

    cat > "$INPUT_DIR/argon.top" <<'EOF'
[ defaults ]
1 2 yes 1.0 1.0

[ atomtypes ]
AR 39.948 0.0 A 0.3400 0.9960

[ moleculetype ]
ARG 1

[ atoms ]
1 AR 1 ARG AR 1 0.0 39.948

[ system ]
Argon minimal smoke system

[ molecules ]
ARG 256
EOF

    cat > "$INPUT_DIR/argon.mdp" <<'EOF'
integrator              = md
dt                      = 0.001
nsteps                  = 10
nstlist                 = 5
cutoff-scheme           = Verlet
rlist                   = 1.0
coulombtype             = Cut-off
rcoulomb                = 1.0
vdwtype                 = Cut-off
rvdw                    = 1.0
tcoupl                  = no
pcoupl                  = no
constraints             = none
pbc                     = xyz
gen_vel                 = yes
gen_temp                = 120
gen_seed                = 20261112
nstenergy               = 1
nstlog                  = 1
nstxout                 = 10
nstvout                 = 0
EOF

    {
        echo "Argon 256-atom smoke system"
        echo "256"
        atom=0
        for ix in 0 1 2 3 4 5 6 7; do
            for iy in 0 1 2 3 4 5 6 7; do
                for iz in 0 1 2 3; do
                    atom=$((atom + 1))
                    x=$(awk -v i="$ix" 'BEGIN { printf "%.3f", 0.25 + 0.35*i }')
                    y=$(awk -v i="$iy" 'BEGIN { printf "%.3f", 0.25 + 0.35*i }')
                    z=$(awk -v i="$iz" 'BEGIN { printf "%.3f", 0.25 + 0.70*i }')
                    printf "%5d%-5s%5s%5d%8.3f%8.3f%8.3f\n" "$atom" ARG AR "$atom" "$x" "$y" "$z"
                done
            done
        done
        echo "3.00000 3.00000 3.00000"
    } > "$INPUT_DIR/argon.gro"

    cat > "$INPUT_DIR/gaussian-h2.com" <<'EOF'
%chk=h2-smoke.chk
%nprocshared=1
%mem=256MB
#p HF/STO-3G SP

H2 Gaussian smoke test

0 1
H 0.0 0.0 0.0
H 0.0 0.0 0.74

EOF
}

test_cp2k_2025_1() {
    init_modules || return 1
    module load cp2k/2025.1-gcc-openmpi-openblas-plumed || return 1
    command -v cp2k.popt >/dev/null 2>&1 || return 1
    module list 2>&1
    cp2k.popt --version > cp2k-version.txt 2>&1 || return 1
    CP2K_DATA_DIR=$(printenv CP2K_DATA_DIR 2>/dev/null || true)
    [ -n "$CP2K_DATA_DIR" ] || return 1
    [ -r "$CP2K_DATA_DIR/BASIS_MOLOPT" ] || return 1
    [ -r "$CP2K_DATA_DIR/GTH_POTENTIALS" ] || return 1
    mkdir -p "$RESULT_DIR/cp2k-2025.1"
    cd "$RESULT_DIR/cp2k-2025.1" || return 1
    mpirun -np 64 cp2k.popt --version >/dev/null 2>&1 || return 1
    mpirun -np 4 cp2k.popt -i "$INPUT_DIR/cp2k-h2.inp" > cp2k.out 2>&1 || return 1
    grep -q "PROGRAM ENDED AT" cp2k.out || return 1
    grep -q "ENERGY| Total FORCE_EVAL" cp2k.out || return 1
    grep -q "CP2K version 2025.1" cp2k-version.txt || return 1
}

test_cp2k_2025_2() {
    init_modules || return 1
    module load cp2k/cp2k-2025.2-plumed || return 1
    command -v cp2k.psmp >/dev/null 2>&1 || return 1
    module list 2>&1
    cp2k.psmp --version > cp2k-version.txt 2>&1 || return 1
    CP2K_DATA_DIR=$(printenv CP2K_DATA_DIR 2>/dev/null || true)
    [ -n "$CP2K_DATA_DIR" ] || return 1
    [ -r "$CP2K_DATA_DIR/BASIS_MOLOPT" ] || return 1
    [ -r "$CP2K_DATA_DIR/GTH_POTENTIALS" ] || return 1
    mkdir -p "$RESULT_DIR/cp2k-2025.2"
    cd "$RESULT_DIR/cp2k-2025.2" || return 1
    mpirun -np 4 cp2k.psmp -i "$INPUT_DIR/cp2k-h2.inp" > cp2k.out 2>&1 || return 1
    grep -q "PROGRAM ENDED AT" cp2k.out || return 1
    grep -q "ENERGY| Total FORCE_EVAL" cp2k.out || return 1
    grep -q "CP2K version 2025.2" cp2k-version.txt || return 1
}

test_orca() {
    init_modules || return 1
    module show orca/5.0.1 >/dev/null 2>&1 || return 77
    module load orca/5.0.1 || return 1
    module list 2>&1
    ORCA_BIN=$(command -v orca 2>/dev/null || true)
    [ -n "$ORCA_BIN" ] || return 1
    mkdir -p "$RESULT_DIR/orca"
    cd "$RESULT_DIR/orca" || return 1
    "$ORCA_BIN" "$INPUT_DIR/orca-h2.inp" > orca.out 2>&1 || return 1
    grep -q "ORCA TERMINATED NORMALLY" orca.out || return 1
    grep -Eq "5\.0\.1" orca.out || return 1
}

test_lammps() {
    init_modules || return 1
    find_and_load_module lammps
    status=$?
    [ "$status" -eq 0 ] || return "$status"
    LMP_BIN=$(command -v lmp 2>/dev/null || true)
    [ -n "$LMP_BIN" ] || LMP_BIN=$(command -v lmp_mpi 2>/dev/null || true)
    [ -n "$LMP_BIN" ] || LMP_BIN=$(command -v lmp_openmpi 2>/dev/null || true)
    [ -n "$LMP_BIN" ] || LMP_BIN=$(command -v lmp_mpi_openmpi 2>/dev/null || true)
    [ -n "$LMP_BIN" ] || LMP_BIN=$(command -v lmp_intel_cpu_intelmpi 2>/dev/null || true)
    [ -n "$LMP_BIN" ] || return 1
    module list 2>&1
    echo "Selected module: $SELECTED_MODULE"
    echo "Executable: $LMP_BIN"
    mkdir -p "$RESULT_DIR/lammps"
    cd "$RESULT_DIR/lammps" || return 1
    "$LMP_BIN" -in "$INPUT_DIR/lammps.in" -log lammps.log -screen none || return 1
    grep -q "Loop time" lammps.log || return 1
    [ -s lammps-smoke.data ] || return 1
}

test_gromacs() {
    init_modules || return 1
    find_and_load_module gromacs
    status=$?
    [ "$status" -eq 0 ] || return "$status"
    GMX_BIN=$(command -v gmx 2>/dev/null || true)
    [ -n "$GMX_BIN" ] || GMX_BIN=$(command -v gmx_mpi 2>/dev/null || true)
    [ -n "$GMX_BIN" ] || return 1
    module list 2>&1
    echo "Selected module: $SELECTED_MODULE"
    echo "Executable: $GMX_BIN"
    mkdir -p "$RESULT_DIR/gromacs"
    cd "$RESULT_DIR/gromacs" || return 1
    "$GMX_BIN" --version > gmx-version.txt 2>&1 || return 1
    "$GMX_BIN" grompp -f "$INPUT_DIR/argon.mdp" -c "$INPUT_DIR/argon.gro" -p "$INPUT_DIR/argon.top" -o argon.tpr > grompp.log 2>&1 || return 1
    "$GMX_BIN" mdrun -deffnm argon -ntmpi 1 -ntomp 1 > mdrun.log 2>&1 || return 1
    [ -s argon.gro ] || return 1
    [ -s argon.log ] || return 1
    grep -q "Finished mdrun" argon.log || return 1
}

test_qe() {
    init_modules || return 1
    find_and_load_module qe
    status=$?
    [ "$status" -eq 0 ] || return "$status"
    QE_BIN=$(command -v pw.x 2>/dev/null || true)
    [ -n "$QE_BIN" ] || return 1
    module list 2>&1
    echo "Selected module: $SELECTED_MODULE"
    echo "Executable: $QE_BIN"
    mkdir -p "$RESULT_DIR/qe"
    cd "$RESULT_DIR/qe" || return 1
    "$QE_BIN" -help > qe-help.txt 2>&1
    status=$?
    if [ "$status" -ne 0 ]; then
        "$QE_BIN" -h > qe-help.txt 2>&1 || return 1
    fi
    grep -Eiq "PWSCF|Quantum ESPRESSO|Program PWSCF" qe-help.txt || return 1
    echo "RUNTIME_ONLY: no pseudopotential supplied; no SCF calculation attempted."
}

test_deepmd() {
    init_modules || return 1
    module show deepmd-kit/r0.11-fenggl >/dev/null 2>&1 || return 77
    module load deepmd-kit/r0.11-fenggl || return 1
    module list 2>&1
    mkdir -p "$RESULT_DIR/deepmd"
    cd "$RESULT_DIR/deepmd" || return 1
    PYTHON_BIN=$(command -v python 2>/dev/null || true)
    [ -n "$PYTHON_BIN" ] || PYTHON_BIN=$(command -v python3 2>/dev/null || true)
    if [ -n "$PYTHON_BIN" ]; then
        "$PYTHON_BIN" -c 'import deepmd; print("DeepMD import PASS", getattr(deepmd, "__version__", "version-not-exposed"))' && return 0
    fi
    if command -v dp >/dev/null 2>&1; then
        dp --version
        return $?
    fi
    return 1
}

test_plumed() {
    init_modules || return 1
    module show plumed/2.5.4-intel17-cjj >/dev/null 2>&1 || return 77
    module load plumed/2.5.4-intel17-cjj || return 1
    module list 2>&1
    PLUMED_BIN=$(command -v plumed 2>/dev/null || true)
    [ -n "$PLUMED_BIN" ] || return 1
    mkdir -p "$RESULT_DIR/plumed"
    "$PLUMED_BIN" --version > "$RESULT_DIR/plumed/version.txt" 2>&1 || return 1
    grep -Eiq "PLUMED" "$RESULT_DIR/plumed/version.txt" || return 1
}

test_gaussian() {
    G16_BIN=$(command -v g16 2>/dev/null || true)
    [ -n "$G16_BIN" ] || G16_BIN=$ROOT/apps/g16/g16
    [ -x "$G16_BIN" ] || G16_BIN=$HOME/apps/g16/g16
    [ -x "$G16_BIN" ] || return 77
    G16_DIR=$(dirname "$G16_BIN")
    PROFILE=$G16_DIR/bsd/g16.profile
    if [ -r "$PROFILE" ]; then
        source "$PROFILE" || return 1
    fi
    export GAUSS_SCRDIR=$RUN_DIR/tmp/gaussian
    mkdir -p "$GAUSS_SCRDIR" "$RESULT_DIR/gaussian"
    cd "$RESULT_DIR/gaussian" || return 1
    "$G16_BIN" < "$INPUT_DIR/gaussian-h2.com" > gaussian.out 2>&1 || return 1
    grep -q "Normal termination of Gaussian" gaussian.out || return 1
}

write_inputs
echo "BSCC-A software smoke matrix"
echo "Job ID: $JOB_ID"
echo "Workspace: $ROOT"
echo "Run directory: $RUN_DIR"
echo "Allocation: partition=amd_256 nodes=1 tasks=64"
echo "CP2K 2025.1 uses the owner's known module and checks a 64-rank MPI startup."
echo
echo "TEST                    STATUS   DETAILS"

run_case cp2k_2025_1 test_cp2k_2025_1
run_case cp2k_2025_2 test_cp2k_2025_2
run_case orca test_orca
run_case lammps test_lammps
run_case gromacs test_gromacs
run_case qe test_qe
run_case deepmd test_deepmd
run_case plumed test_plumed
run_case gaussian test_gaussian

echo
echo "========== SUMMARY TSV =========="
cat "$SUMMARY"
echo
echo "Full logs and application outputs: $RUN_DIR"

if awk -F '\t' '$2 == "FAIL" { failed=1 } END { exit !failed }' "$SUMMARY"; then
    echo "SUITE_STATUS=FAIL"
    exit 1
fi

echo "SUITE_STATUS=PASS_WITH_POSSIBLE_SKIPS"
echo "A SKIP means the module or required executable was unavailable; it is not a PASS."
