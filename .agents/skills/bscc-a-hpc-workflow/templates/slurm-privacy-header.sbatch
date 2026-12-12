# BSCC-A Slurm privacy header
# Copy these directives into each generated batch script.
# The remote job working directory must be an opaque, non-descriptive run ID
# below /public1/home/<resolved-ssh-user>/wcl/hpc/jobs/ (never a project/system name).
# Ensure the logs directory exists with mode 700 before calling sbatch.

#SBATCH --job-name=wcl
#SBATCH --output=/public1/home/%u/wcl/hpc/logs/wcl-%j.out
#SBATCH --error=/public1/home/%u/wcl/hpc/logs/wcl-%j.err

# Put this near the beginning of the script, before creating any job files:
umask 077
