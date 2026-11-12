%chk=h2-smoke.chk
%nprocshared=1
%mem=256MB
#p HF/STO-3G SP

H2 Gaussian smoke test

0 1
H 0.0 0.0 0.0
H 0.0 0.0 0.74

