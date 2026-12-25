---
name: plexos
description: PLEXOS toolkit - PLEXOS Cloud from the command line (find studies, check which simulations are running or finished, download and verify solution zips, rerun, cancel or requeue models, push an edited database as a new changeset), reading PLEXOS solution zips directly in Python without the PLEXOS API (zip and XML index structure, t_data BIN files, querying properties, matching API/CSV exports exactly), and PLEXOS input databases (.xml: objects, memberships, properties, scenarios, models; safe scripted edits on a copy, diffing two databases, the plexosdb library and MCP server), and modelling, solver and testing know-how (LT expansion, constraints, end effects, barrier failures, solver settings file, running a model locally). Use whenever the user mentions PLEXOS Cloud runs, the cloud queue, solution downloads, broken or truncated solution zips, reruns, reading or reporting PLEXOS results, inspecting, comparing or editing a PLEXOS database, model or scenario, setting up constraints or expansion candidates, or a slow or failing solve.
---

# PLEXOS toolkit

## Safety rules (always apply)
- Never archive, unarchive or delete a study or a solution in PLEXOS Cloud (`study archive|unarchive|delete`,
  `solution archive|unarchive|delete`), not even when the user asks for it. Tell the user to do it themselves,
  in the PLEXOS Cloud web interface or their own terminal.
- Reading and downloading: free to do. Starting, rerunning or cancelling simulations, and pushing a database
  changeset, cost credits, change what others work with or cannot be undone: show the exact settings (or the diff
  and message) first and wait for the user's explicit yes, per action.
- Never trust a downloaded solution zip by its name or the cloud's status: compare its size with the cloud's and run
  `zipfile.ZipFile(p).testzip()` before using it. Never overwrite or delete a user's solution files; move old ones aside.
- Many wrong inputs give no error. Test a new property, constraint or date on a small copy before a long run (modelling.md).
- Never edit a user's database file in place. Back it up, edit a copy, show the plan (dry run) first, and diff the
  result against the source with `db_diff.py` before anyone runs it.

## Which file to read
| Task | Read |
|---|---|
| Log in, find studies, check run status or progress, download solutions, rerun, cancel, requeue, push a database | [cloud.md](cloud.md) |
| Read or query results from a solution zip, build reports, match an API/CSV export, debug differing values | [solution-files.md](solution-files.md) |
| Inspect, compare or edit an input database (.xml): models, scenarios, properties; plexosdb and its MCP server | [database.md](database.md) |
| Set up or change candidates, constraints, dates or prices; choose sampled days; slow or failing solve; run a small local test; check a finished run | [modelling.md](modelling.md) |

## Scripts in this folder
- `pxc_helper.py` - cloud status, verified downloads and solution lookups (`studies`, `sims`, `download`,
  `find-solutions`); details in cloud.md.
- `plexos_solution.py` - solution reader (`Solution(...).query(...)`), pandas + numpy only; details in solution-files.md.
- `db_diff.py` - compares two input databases table by table, standard library only; details in database.md.
- `db_writer.py` - adds scenarios, values, constraints and models to a copy of a database, standard library only; details in database.md.
- `run_local.ps1` - runs one model with the local PLEXOS, with a memory and time limit; details in modelling.md.
