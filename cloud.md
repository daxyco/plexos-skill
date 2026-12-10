# PLEXOS Cloud CLI

Safety rules: see SKILL.md (they apply to everything here).

## Setup and login
- Executable: `plexos-cloud.exe` (aliases `pxc`, `plexos-cloud`). Default install: `%LOCALAPPDATA%\Programs\PLEXOS.Cloud\plexos-cloud.exe`.
  Installed from PLEXOS Cloud > grid icon (Marketplace) > Tools > PLEXOS Cloud Toolkit. If it is not on PATH in this shell, call it by the full path.
- Login is the user's step (browser device code): `pxc auth login`. Check with `pxc auth status`.
  Region: `pxc environment set NA|APAC|EMEA` (changing it logs out).
- Always add `--format json --quiet` when parsing output. List output may come as several JSON arrays (pages): parse with a raw_decode loop, not one `json.loads`.
- Model names must be passed as repeated options: `--models A --models B` (space-separated values fail).
- Docs (need a login in the browser): https://docs.energyexemplar.com/plexos-cloud/cli/cli-toolkit


## Helper script (read-only and downloads)
`python "%USERPROFILE%\.claude\skills\plexos\pxc_helper.py" <command>`
- `studies --match <part of the study name>` - study IDs and names
- `sims --study <studyId> [--match DRS23] [--active] [--progress]` - status per simulation, with % done for running ones
- `download --study <studyId> --out <empty folder> MODEL [MODEL ...]` - latest successful run per model, Raw zip,
  size + zip test; failures renamed `*.BROKEN.zip` with the number of bytes missing at the start. Exit code 1 if any model failed.
  Place the good zips afterwards with the project's own placement script.

## Plain CLI commands
| Task | Command |
|---|---|
| Studies | `pxc study list --orderBy LastUpdatedAtUtc --descending --top 250` |
| Latest database version | `pxc study changeset get-latest --studyId <id>` |
| Simulations of a study | `pxc simulation list --studyId <id> --orderBy CreatedAt --descending --top 250` |
| One batch | `pxc simulation list --executionId <id>` |
| Progress | `pxc simulation progress --simulationId <id>` |
| Solutions of a run | `pxc solution list --simulationId <id>` (types Log, Raw, LogDiagnostic) |
| Cloud file size | `pxc solution files list --solutionId <id> --type Raw` |
| Download zip | `pxc solution files download --solutionId <id> --type Raw -d <folder> [--overwrite]` |
| Engines | `pxc simulation engine list` |
| Cancel one run | `pxc simulation cancel --simulationId <id>` (progress is lost; a cancelled run restarts from 0) |

## Run or rerun models (approval first)
Preview with `--jsonOnly` (sends nothing), show it to the user, then run the same command without `--jsonOnly`:
```
pxc simulation enqueue standard --jsonOnly --studyId <id> --changesetId <latest> --models <M1> --models <M2> \
    --engineId <engineId> --cpuCores 4 --memoryInGb 32 --locale 2057 --simulationRunType ModelDistributionRun \
    --notes "<why>"
```
- UI "Parallel" = `--simulationRunType ModelDistributionRun` (one machine per model). Default would be SingleRun.
- UI "4C 32GB RAM" = `--cpuCores 4 --memoryInGb 32`. Locale 2057 = English (UK); the CLI default is 1033 (en-US).
- PLEXOS 10R8: engine `10.0 R08` (10.000.008.21153, id 106d9eac-fd6b-4a26-90c9-11d16326c2b9 in EMEA) - not the "10.0R08 Beta".
  Check with `pxc simulation engine list` if unsure.
- Use the study's latest changeset unless the user names another; say if it differs from the original runs.
- Tenant limit seen: 8 simulations at a time. Extra runs wait as Queued and start by themselves.
  To make room: cancel the least advanced runs only on the user's yes, then requeue them with the same settings.
- After enqueueing, confirm with `simulation list --executionId <id>` (cores, memory, engine, changeset) and save the enqueue output.
