# plexos skill

Claude Code skill for PLEXOS work:
- **PLEXOS Cloud CLI**: find studies, check simulation status and progress, download and verify solution zips,
  rerun or requeue models ([cloud.md](cloud.md), helper `pxc_helper.py`).
- **Solution files**: read PLEXOS solution zips directly in Python, without the PLEXOS API
  ([solution-files.md](solution-files.md), reader `plexos_solution.py`).

Start with [SKILL.md](SKILL.md): it holds the safety rules and points to the right file.

## Install
Put this folder at `%USERPROFILE%\.claude\skills\plexos\` (so `SKILL.md` is directly inside), then restart Claude Code:

```powershell
git clone https://github.com/daxyco/plexos-skill "$env:USERPROFILE\.claude\skills\plexos"
```

Without Git: Code > Download ZIP on GitHub, unpack, rename the folder to `plexos` and move it there.
Update later with `git -C "$env:USERPROFILE\.claude\skills\plexos" pull`.

The cloud part also needs the PLEXOS Cloud Toolkit (PLEXOS Cloud > Marketplace > Tools) and `pxc auth login` once.
The reader needs Python with pandas and numpy.
