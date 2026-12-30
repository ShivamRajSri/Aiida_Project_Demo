# Quantum ESPRESSO workchains in AiiDA
- `PwCalculation` (`quantumespresso.pw`): one pw.x run.
- `PwBaseWorkChain` (`quantumespresso.pw.base`): runs pw.x and restarts it automatically on known errors. Prefer it over `PwCalculation`.
- `PwRelaxWorkChain` (`quantumespresso.pw.relax`): geometry optimization, repeated until the volume converges.
- `PwBandsWorkChain` (`quantumespresso.pw.bands`): optional relaxation, SCF, then band structure along a high-symmetry path.
- `PdosWorkChain` (`quantumespresso.pdos`): density of states and projected density of states.
- `PhBaseWorkChain` (`quantumespresso.ph.base`): phonons with ph.x.

## Relax a structure with a protocol
Protocols choose cutoffs, k-points and thresholds for you.

```python
from aiida import load_profile, orm
from aiida.engine import submit
from aiida.plugins import WorkflowFactory

load_profile()
PwRelaxWorkChain = WorkflowFactory('quantumespresso.pw.relax')
builder = PwRelaxWorkChain.get_builder_from_protocol(
    code=orm.load_code('pw@localhost'),
    structure=orm.load_node(1010),     # PK of a StructureData
)
node = submit(builder)
print(node.pk)
```

## Load a structure from a CIF file
```python
from ase.io import read
from aiida import orm

structure = orm.StructureData(ase=read('silicon.cif'))
structure.store()
print(structure.pk)
```
On the command line: `verdi data core.structure import ase silicon.cif`.

# Quantum ESPRESSO input parameters

## calculation types
`scf` computes the ground-state energy at fixed geometry. `nscf` and `bands` reuse the SCF density on other k-points. `relax` moves the atoms in a fixed cell. `vc-relax` moves the atoms and also changes the cell. Use `relax` for slabs and molecules, and `vc-relax` for bulk crystals whose lattice parameters you want.

## ecutwfc and ecutrho
`ecutwfc` is the kinetic-energy cutoff for wavefunctions, in Ry; a higher value is more accurate and slower. Typical values are 30-90 Ry, and the right value depends on the pseudopotentials. `ecutrho` is the cutoff for the charge density: 4 times `ecutwfc` for norm-conserving, and about 8 to 12 times for ultrasoft and PAW pseudopotentials. Start from the cutoffs that SSSP recommends, then run a convergence test: increase the cutoff until the energy per atom changes by less than your target, for example 1 meV.

## k-points
A denser mesh samples the Brillouin zone better. Metals need denser meshes than insulators. The larger the cell, the fewer k-points you need. In AiiDA set `kpoints_distance` (in 1/angstrom); 0.15 is dense and 0.3 is coarse. Always test convergence.

## occupations, smearing and degauss
Use `occupations = 'fixed'` for insulators with a gap, and `'smearing'` for metals or when unsure. `smearing = 'cold'` (Marzari-Vanderbilt) with `degauss` of 0.01-0.02 Ry is a common choice for metals.

## mixing_beta, conv_thr and electron_maxstep
`mixing_beta` (default 0.7) is the fraction of the new density mixed in at each SCF step. Lower it to 0.2-0.4 when the SCF oscillates. `conv_thr` is the energy threshold for SCF convergence, and `electron_maxstep` (default 100) the maximum number of iterations.

## forc_conv_thr and etot_conv_thr
Convergence thresholds on forces (Ry/bohr) and on the total energy (Ry) for ionic minimization. Both must be satisfied. The defaults are 1.0e-3 and 1.0e-4.

# Band gaps from DFT
PBE and LDA underestimate band gaps, often by 30-50%: silicon comes out near 0.6 eV instead of the experimental 1.12 eV. Use hybrid functionals (HSE06) or GW for quantitative gaps. DFT+U helps with localized d and f electrons.

# Pseudopotentials
Install SSSP with `aiida-pseudo install sssp`, or PseudoDojo with `aiida-pseudo install pseudo-dojo`. SSSP *efficiency* is for everyday work, and *precision* is for tighter accuracy. List families with `aiida-pseudo list`.
