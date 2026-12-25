# PLEXOS Cloud CLI

Safety rules: see SKILL.md (they apply to everything here).

## Setup and login
- Executable: `plexos-cloud.exe` (aliases `pxc`, `plexos-cloud`). Default install: `%LOCALAPPDATA%\Programs\PLEXOS.Cloud\plexos-cloud.exe`.
  Installed from PLEXOS Cloud > grid icon (Marketplace) > Tools > PLEXOS Cloud Toolkit. If it is not on PATH in this shell, call it by the full path.
- Login is the user's step (browser device code): `pxc auth login`. Check with `pxc auth status`.
  Region: `pxc environment set NA|APAC|EMEA` (changing it logs out).
- `pxc auth status` answers at once (on stderr). Check it before every data call in a loop, and stop the loop when it says Not Authenticated:
  with an expired login each data call opens a login tab in the browser. Try a login a few times at most.
- Browser says "Sign-in Complete" but `auth login` fails: the user deletes the site data of `energyexemplar` in the browser and logs in again (worked once).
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
- `find-solutions --study <studyId> [--match <model regex>] <solutionId> [...]` - model, simulation id and run date
  for solution ids (full or the first 8 characters). `--match` makes it much faster (one CLI call per simulation).

## Plain CLI commands
| Task | Command |
|---|---|
| Studies | `pxc study list --orderBy LastUpdatedAtUtc --descending --top 250` |
| Latest database version | `pxc study changeset get-latest --studyId <id>` |
| Simulations of a study | `pxc simulation list --studyId <id> --orderBy CreatedAt --descending --top 250` |
| One batch | `pxc simulation list --executionId <id>` |
| Progress | `pxc simulation progress --simulationId <id>` |
| Live log, time left | `pxc simulation monitor --simulationId <id> --output Raw` (never ends by itself, see below) |
| Solutions of a run | `pxc solution list --simulationId <id>` (types Log, Raw, LogDiagnostic) |
| Cloud file size | `pxc solution files list --solutionId <id> --type Raw` |
| Download zip | `pxc solution files download --solutionId <id> --type Raw -d <folder> [--overwrite]` |
| Engines | `pxc simulation engine list` |
| Cancel one run | `pxc simulation cancel --simulationId <id>` (progress is lost; a cancelled run restarts from 0) |

## How long will a running simulation still take?
Use the engine's own estimate from the live log, not percent done x elapsed time. After every finished step it writes:
`Completed ST Schedule Step 49 of 364. Time: 00:00:16.5. Elapsed: 00:14:29.3. Remaining: 01:33:08.4. Memory: ...`
```
timeout 25 "$PXC" simulation monitor --simulationId <id> --output Raw </dev/null 2>&1 \
    | grep -aE '^Completed .* Remaining:' | tail -1
```
- `monitor` replays the log from step 1, then keeps streaming until stopped, so always wrap it in `timeout`.
  Several runs: start one per simulation in the background and `wait`.
- For parsing, the default output (StepData) is JSON with `Step`, `Steps`, `Elapsed` and `Left`. Use only the timing
  fields: Load, Generation, Price etc. came back the same for every step and model.
- The first steps give a poor estimate (seen: 34 min after step 1, 1 h 35 min after step 46). Quote it with the step count.
- For a batch, the last run to finish sets the end time. Queued runs have no log yet.
- **ST:** useful (checked 21 Dec 2026, engine 11.0 R05).
- **LT:** usually no estimate (from Danilo). The line appears only after a step finishes, and LT is normally run in a
  single step, so it shows 0% until it reaches 100%. That is not a stuck run. With several steps or a rolling horizon
  values do appear, but they are very unreliable because step durations vary wildly: use an earlier run instead (below).
- **Estimate from an earlier run** (Danilo's method; for LT with several steps or a rolling horizon, and better than the
  log for ST too). Run times stay similar between runs if the model changes are not significant.
  1. Find a finished run of the same or a close model: same horizon and number of steps, engine and machine size.
     Look in the project's solution folders first, then in the study's finished simulations.
  2. Read its step times from the `*Log.txt` inside the solution zip, or download the log: `pxc solution list`, type
     `Log`, then `pxc solution files download --solutionId <id> --type Log -d <folder>`. `monitor` refuses finished runs.
     Match `Completed LT Plan Step` or `Completed ST Schedule Step`; skip the PASA lines.
  3. After step k: time left = new elapsed(k) x (old total / old elapsed(k) - 1). Also quote new elapsed(k) / old elapsed(k):
     far from 1 means the change affects the solve time, so the estimate is less certain.
  4. If no step has finished yet, or LT runs in one step, the only guide is the old total. Quote it as that.
  Test, ST 2050 with start costs against the run without: at 5-10% done, the log was 4-5 min too high and this method
  about 1 min too low, with 10-11 min left; from 50% on both were within 1 min. One run only; not yet tested on LT.
- Do not carry a duration over from one model year to another: ST 2050 finished in under 15 min while ST 2035, also
  one year on the same machine size, still showed over 90 min left.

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
- **Machine size:** LT needs memory, not cores. The pairs are fixed: 2/16, 4/32, 8/64, 16/128, 20/160, 32/256 (cores/GB); other pairs are refused.
  Estimate the memory from an earlier log (modelling.md, Solver). 8 cores were as fast as 16 for the same LT.
- **`PLEXOS_SolverParam.xml` is not loaded in the cloud**, even when it is in the pushed study: no cloud log had the line
  `Loaded solver parameter file` (10.0 R08, checked 25 Dec 2026). Only settings inside the database (Performance object) work.
  A model that needs that file runs on a local machine, or in the cloud with fewer sampled days.
- LT shows 0% until the end, so read the live log (`monitor`): barrier iterations that end in numerical trouble mean hours of simplex.
- Use the study's latest changeset unless the user names another; say if it differs from the original runs.
- Tenant limit seen: 8 simulations at a time. Extra runs wait as Queued and start by themselves.
  To make room: cancel the least advanced runs only on the user's yes, then requeue them with the same settings.
- After enqueueing, confirm with `simulation list --executionId <id>` (cores, memory, engine, changeset) and save the enqueue output.

## Pitfalls
- **Expired login**: the CLI waits for a browser login instead of failing, so scripts hang. The helper stops after
  5 minutes with a message; then the user runs `pxc auth login` again.
- **Similar study names** (a copy gets the suffix ` 2`): always quote the study **name and id** to the user, and
  check with `studies --match` which one the web page they are looking at belongs to.
- **Status is not proof**: a run can be `CompletedSuccess` and still give a broken download (next section).

## Broken downloads (first 100 MiB missing)
Some stored solution zips download without their first 104,857,600 bytes, in the browser and the CLI alike, while
the cloud lists the full size. The zip cannot be repaired (t_data_0.BIN is lost); the fix is a rerun.
- `download` detects it (size check, plus the number of bytes missing at the start) and renames the file `*.BROKEN.zip`.
- Keep the broken files; collect the ids with `find-solutions` for a case with Energy Exemplar support.
- Rerun the affected models (approval first, see below) and download the new run.

## Edit the database and push it to the cloud (approval first)
A push creates a new changeset of the study for everyone who uses it, so treat it like a run: show the diff and
the message, and push only on the user's explicit yes.
1. Clone into an empty folder (outside project folders): `pxc study clone --studyId <id> --skip-datahub-files`
   (skip the time-series files when only the XML is edited). Back up the cloned XML first.
2. Edit the XML in place in the clone, following database.md (dry run, changelog **outside** the clone folder,
   `db_diff.py` against the backup).
3. From inside the clone folder: `pxc study changeset get-status --studyId <id>` must show only your outgoing change (no incoming changes;
   if there are, `changeset pull` first and redo the edit on the new version).
4. On the user's yes: `pxc study changeset push --studyId <id> --message "<what and why>"`.
5. `pxc study changeset get-latest --studyId <id>` gives the new changeset id to run the models with.
The database keeps its file name in the study: copy the new version over the cloned file, do not add a second `.xml`. New data files go into the clone too.
New objects need new GUIDs, never copied ones: the cloud refuses the database otherwise. If a second clone is refused, `pxc study list-local` shows where the first one is.
On a `--skip-datahub-files` clone, deleting a data file the study still references is not recorded on push.
