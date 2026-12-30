# What is AiiDA?
AiiDA is an open-source Python framework for managing, automating and sharing computational workflows. It runs calculations on local or remote computers, and records every input, output and step in a provenance graph, so that results can be reproduced. It is widely used in computational materials science, and plugins connect it to codes such as Quantum ESPRESSO, VASP, CP2K and Wannier90.

# Provenance graph
AiiDA stores data and processes as nodes in a directed acyclic graph. Links connect them: a process has *input* links from data nodes, and *create* or *return* links to its outputs. Calculations create data. Workflows call other processes and return data that already exists. Each node has a PK (an integer, unique only within one database) and a UUID (unique everywhere). Draw the graph of a node with `verdi node graph generate <PK>`.

# Main concepts

## PK and UUID
The PK is a short integer that identifies a node in your own database. The UUID stays the same when you export data to another database, so use the UUID when sharing. Load either with `load_node(<identifier>)`.

## CalcJob, calcfunction, WorkChain and workfunction
- `calcfunction`: a Python function that creates new data and runs locally.
- `CalcJob`: runs an external code, usually through a job scheduler. Example: `PwCalculation`.
- `workfunction`: a Python function that calls other processes.
- `WorkChain`: a class with an outline of steps. It saves a checkpoint between steps, so it survives a restart of the daemon. Use it for long, multi-step workflows.

## Submit a WorkChain to the daemon: run and submit
`run` executes the process in the current interpreter and blocks until it finishes. `submit` hands it to the daemon and returns the process node at once. `submit` needs a running daemon and a message broker (the built-in ZeroMQ broker, or RabbitMQ).

```python
from aiida import load_profile
from aiida.engine import submit
from aiida.plugins import WorkflowFactory

load_profile()
MyWorkChain = WorkflowFactory('<ENTRY POINT>')
builder = MyWorkChain.get_builder()
builder.x = 1               # set each input on the builder
node = submit(builder)      # returns immediately
print(node.pk)
```

To run it in the current interpreter instead, use `results = run(builder)`. Start the daemon with `verdi daemon start`, and follow the process with `verdi process list` or `verdi process report <PK>`. Do not use `submit` inside a WorkChain; use `self.submit` there.

## Process states
`created`, `running`, `waiting`, `finished`, `excepted`, `killed`. A process that is `finished` can still have failed: check that its exit status is 0. `Finished [410]` means it ended with exit code 410. `node.is_finished_ok` is true only for exit status 0.

# Everyday commands

## Check a process
- `verdi process list` shows active processes; add `-a` for all, `-p 1` for the last day, and `-S finished` or `-X` (failed) to filter.
- `verdi process show <PK>` shows inputs, outputs and the exit code.
- `verdi process status <PK>` shows the tree of sub-processes.
- `verdi process report <PK>` shows log messages.

## Look at the files of a calculation
- `verdi calcjob inputcat <PK>` and `verdi calcjob outputcat <PK>` print the main input and output.
- `verdi calcjob res <PK>` prints the parsed results.
- `verdi calcjob gotocomputer <PK>` opens a shell in the working directory.

## Daemon
`verdi daemon start`, `verdi daemon stop`, `verdi daemon restart`, `verdi daemon status`, `verdi daemon logshow`, and `verdi daemon incr <N>` to add workers. `verdi status` checks the profile, storage, broker and daemon together.

## Kill, pause and resume
`verdi process kill <PK>`, `verdi process pause <PK>`, `verdi process play <PK>`.

# Installing AiiDA
```bash
pip install aiida-core
verdi presto
```
`verdi presto` creates a profile with sensible defaults. It uses SQLite for storage. For the message broker it uses RabbitMQ if that is running, and otherwise the built-in ZeroMQ broker (since AiiDA 2.9). For heavy use, install PostgreSQL and RabbitMQ and run `verdi presto --use-postgres`. Add Quantum ESPRESSO support with `pip install aiida-quantumespresso`, and pseudopotentials with `aiida-pseudo install sssp`.

# Setting up a computer and a code
1. `verdi computer setup` defines the host name, transport (`core.local` or `core.ssh`), scheduler (such as `core.slurm` or `core.direct`) and work directory.
2. `verdi computer configure core.ssh <COMPUTER>` sets the connection options.
3. `verdi computer test <COMPUTER>` checks that it works.
4. `verdi code create core.code.installed` registers an executable on that computer, with its default plugin such as `quantumespresso.pw`.
5. `verdi code list` shows the label to use, for example `pw@localhost`.

# QueryBuilder recipes

## Find failed calculations
```python
from aiida import orm

qb = orm.QueryBuilder()
qb.append(
    orm.CalcJobNode,
    filters={'attributes.exit_status': {'!==': 0}, 'attributes.process_state': 'finished'},
    project=['id', 'attributes.exit_status', 'ctime'],
)
for pk, status, ctime in qb.iterall():
    print(pk, status, ctime)
```

## Processes from the last 7 days with their total energy
```python
from datetime import timedelta
from aiida import orm
from aiida.common import timezone
from aiida.plugins import WorkflowFactory

PwRelaxWorkChain = WorkflowFactory('quantumespresso.pw.relax')
qb = orm.QueryBuilder()
qb.append(
    PwRelaxWorkChain,
    tag='relax',
    filters={
        'attributes.exit_status': 0,
        'ctime': {'>': timezone.now() - timedelta(days=7)},
    },
    project=['id'],
)
qb.append(orm.Dict, with_incoming='relax', edge_filters={'label': 'output_parameters'},
          project=['attributes.energy'])
print(qb.all())
```

## Find structures containing an element
```python
qb = orm.QueryBuilder()
qb.append(orm.StructureData, filters={'extras.formula': {'like': '%Si%'}}, project=['*'])
```
This works only if you stored the formula as an extra. Otherwise load the structures and check `structure.get_formula()`.
