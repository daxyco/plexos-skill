---
name: plexos
description: PLEXOS toolkit - PLEXOS Cloud from the command line (find studies, check which simulations are running or finished, download and verify solution zips, rerun, cancel or requeue models) and reading PLEXOS solution zips directly in Python without the PLEXOS API (zip and XML index structure, t_data BIN files, querying properties, matching API/CSV exports exactly). Use whenever the user mentions PLEXOS Cloud runs, the cloud queue, solution downloads, broken or truncated solution zips, reruns, or reading, querying or reporting PLEXOS results from solution files.
---

# PLEXOS toolkit

## Safety rules (always apply)
- Never archive, unarchive or delete a study or a solution in PLEXOS Cloud (`study archive|unarchive|delete`,
  `solution archive|unarchive|delete`), not even when the user asks for it. Tell the user to do it themselves,
  in the PLEXOS Cloud web interface or their own terminal.
- Reading and downloading: free to do. Starting, rerunning or cancelling simulations costs credits or cannot be undone:
  show the exact settings first and wait for the user's explicit yes, per action.
- Never trust a downloaded solution zip by its name or the cloud's status: compare its size with the cloud's and run
  `zipfile.ZipFile(p).testzip()` before using it. Never overwrite or delete a user's solution files; move old ones aside.

## Which file to read
| Task | Read |
|---|---|
| Log in, find studies, check run status or progress, download solutions, rerun, cancel, requeue | [cloud.md](cloud.md) |
| Read or query results from a solution zip, build reports, match an API/CSV export, debug differing values | [solution-files.md](solution-files.md) |

## Scripts in this folder
- `pxc_helper.py` - cloud status and verified downloads (`studies`, `sims`, `download`); details in cloud.md.
- `plexos_solution.py` - solution reader (`Solution(...).query(...)`), pandas + numpy only; details in solution-files.md.
