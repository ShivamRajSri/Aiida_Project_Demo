# Quantum ESPRESSO error messages

## convergence NOT achieved after N iterations: stopping
The SCF cycle hit `electron_maxstep`. In AiiDA this is exit code 410 (`ERROR_ELECTRONIC_CONVERGENCE_NOT_REACHED`).
Fix: look at how "estimated scf accuracy" evolves. If it oscillates, reduce `mixing_beta` to 0.3 or lower. If it decreases slowly, raise `electron_maxstep`. For metals use smearing and more k-points. For slabs, use `mixing_mode = 'local-TF'`. For magnetic systems, check `starting_magnetization`.

## Error in routine cdiaghg or rdiaghg: S matrix not positive definite, problems computing cholesky
The iterative diagonalization broke down.
Fix: change `ELECTRONS.diagonalization` from `david` to `paro` or `cg`. Check that no two atoms overlap, that the lattice units are right, and that the pseudopotentials are not corrupted. Using fewer processes for linear algebra (`-nd 1`) can also help.

## Error in routine c_bands: too many bands are not converged
Fix: change `diagonalization` to `cg` or `paro`, reduce `mixing_beta`, or remove excess empty bands (`nbnd`). A bad geometry or a cutoff that is too low also causes this.

## Error in routine electrons: charge is wrong
The integrated charge does not match the number of electrons, usually because the system is metallic but `occupations` is `fixed`.
Fix: set `occupations = 'smearing'` with `degauss` around 0.01-0.02 Ry, or increase `nbnd`.

## Error in routine setup or iosys: system is metallic, specify occupations
The number of electrons is odd, or the bands cross the Fermi level, and no occupations were given.
Fix: set `occupations = 'smearing'`, `smearing = 'cold'` and `degauss = 0.01`. If the total number of electrons is not what you expect, check `tot_charge` and the pseudopotential valences.

## Error in routine readpp: file not found, or pseudopotential file cannot be read
Fix: in AiiDA, make sure every kind in the structure has a pseudopotential: `builder.pw.pseudos = family.get_pseudos(structure=structure)`. Check the installed families with `aiida-pseudo list`.

## Error in routine check_atoms: atoms are overlapping, or differ by a lattice vector
Two atoms sit at the same position, often because of a CIF with partial occupancies or because of wrong units (crystal or angstrom).
Fix: inspect the structure with `verdi data core.structure show <PK>`, and remove duplicates.

## Error in routine scale_h: Not enough space allocated for radial FFT: try restarting with a larger cell_factor
The cell changed a lot during `vc-relax`. In AiiDA this is exit code 542.
Fix: restart from the last structure with a larger `CELL.cell_factor`, for example 4.

## Error in routine divide_class_k or some nodes have no k-points
Too many k-point pools for the number of k-points. In AiiDA this is exit code 481.
Fix: reduce `-nk` in `settings.CMDLINE`.

## bfgs failed after N scf cycles and M bfgs steps: history already reset at previous step
In AiiDA this is exit code 520. Forces and energies are inconsistent, or the structure is already near the minimum.
Fix: use a tighter `conv_thr`, a higher `ecutwfc`, a smaller `trust_radius_min`, or `ion_dynamics = 'damp'`.

## Job killed, out of memory, oom-kill, or signal 9
In AiiDA this can be exit code 110 (`ERROR_SCHEDULER_OUT_OF_MEMORY`) or 312 (incomplete stdout).
Fix: request more memory or nodes, use fewer pools, or lower `ecutrho` if it is higher than the pseudopotentials need.

# AiiDA operational problems

## Process stuck in the created state
The daemon has not picked the process up. The daemon is not running, all its slots are taken, or the broker lost the task.
Fix: run `verdi status`, then `verdi daemon start`. If the daemon log warns about used slots, run `verdi daemon incr 2`. If the daemon runs and nothing moves, stop it and run `verdi process repair`, then start it again.

## Process stuck in the waiting state, or paused
`waiting` is normal while the job is in the scheduler queue. If the process is *paused*, AiiDA failed several times to connect to the computer or to submit, and paused it (exponential backoff mechanism).
Fix: read the cause with `verdi process report <PK>`, fix the connection (`verdi computer test <COMPUTER>`), and then run `verdi process play <PK>`.

## Process is excepted
An unhandled Python exception stopped the process. It cannot be resumed.
Fix: read the traceback with `verdi process report <PK>`, fix the code or input, restart the daemon with `verdi daemon restart` so that it loads the new code, and submit again.

## Daemon does not see code changes, or ModuleNotFoundError or ImportError in the daemon
Fix: the workflow module must be importable by the daemon: put it in an installed package or on `PYTHONPATH`. Run `verdi daemon restart` after each change.

## Cannot connect to the broker or to RabbitMQ
`verdi status` shows the broker in red.
Fix: if the profile uses RabbitMQ, start the RabbitMQ service. If it uses the built-in ZeroMQ broker (AiiDA 2.9 or later), start the daemon, which starts the broker too. A profile without any broker cannot use the daemon or `submit`, or play, pause and kill processes; it can still use `run`. To switch an existing profile to RabbitMQ, run `verdi profile configure-broker core.rabbitmq`.
