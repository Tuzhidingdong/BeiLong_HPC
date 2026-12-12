> **Historical note — superseded.** This was an initial connection attempt before the dedicated public-key SSH alias was configured. The later sanitized SSH validation record confirms successful public-key authentication through the local alias.

# Historical acceptance attempt — sanitized

The initial attempt found that the workstation's SSH alias did not resolve to the intended endpoint and that a password-based login attempt was rejected by the server's password policy. The user subsequently configured a dedicated local SSH alias and verified public-key authentication.

Exact account names, endpoint hostnames/IP addresses, local workstation paths, SSH public-key fingerprints, server host-key fingerprints, and login-node names are intentionally omitted. Those values remain in the local SSH configuration and known-hosts store.

No password, passphrase, private-key material, or access token was recorded in this report. No files were uploaded, no remote configuration was changed, and no Slurm job was submitted during the initial attempt.

This historical note is not an operational runbook. For current use, read the local route file and dedicated SSH configuration, resolve the effective user with OpenSSH, and perform a fresh read-only identity/workspace check before any remote operation.
