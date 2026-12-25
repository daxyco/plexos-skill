# plexos skill

Claude Code skill for PLEXOS work:
- **PLEXOS Cloud CLI**: find studies, check simulation status and progress, download and verify solution zips,
  rerun or requeue models, find which run a broken solution came from, push an edited database
  ([cloud.md](cloud.md), helper `pxc_helper.py`).
- **Solution files**: read PLEXOS solution zips directly in Python, without the PLEXOS API
  ([solution-files.md](solution-files.md), reader `plexos_solution.py`).
- **Input databases**: how the XML tables link up, editing a database safely on a copy, comparing two databases,
  and the plexosdb library and MCP server ([database.md](database.md), tool `db_diff.py`).
- **Modelling and solving**: tested lessons on LT expansion, constraints, end effects, solver trouble and small local tests
  ([modelling.md](modelling.md), tool `run_local.ps1`; to add data to a copy of a database: `db_writer.py`).

Start with [SKILL.md](SKILL.md): it holds the safety rules and points to the right file.

## Install
Put this folder at `%USERPROFILE%\.claude\skills\plexos\` (so `SKILL.md` is directly inside), then restart Claude Code:

```powershell
git clone https://github.com/daxyco/plexos-skill "$env:USERPROFILE\.claude\skills\plexos"
```

Without Git: Code > Download ZIP on GitHub, unpack, rename the folder to `plexos` and move it there.
Update later with `git -C "$env:USERPROFILE\.claude\skills\plexos" pull`.

## Requirements
| Part | Needs |
|---|---|
| Cloud | PLEXOS Cloud Toolkit (PLEXOS Cloud > Marketplace > Tools), then `pxc auth login` once |
| Solution reader | Python with pandas and numpy |
| `db_diff.py`, `db_writer.py` | Python only |
| `run_local.ps1` | PLEXOS Desktop with a free license |
| plexosdb MCP server (optional) | [uv](https://docs.astral.sh/uv/) (`pip install uv`) |

### Optional: plexosdb MCP server (read-only)
Lets Claude query a PLEXOS database (.xml) directly. Add this to `mcpServers` in `%USERPROFILE%\.claude.json`
(every project) or to a `.mcp.json` in a project folder (that folder only), then restart Claude Code:

```json
{
  "mcpServers": {
    "plexosdb": {
      "command": "uvx",
      "args": ["--from",
        "git+https://github.com/NatLabRockies/plexosdb@0bb8a1e33a3204bef295c853a963620e7525dd40#subdirectory=src/plexosdb-mcp",
        "plexosdb-mcp", "--read-only"]
    }
  }
}
```

It is pinned to a tested commit (the server is not on PyPI). `--read-only` means it cannot write any file; see
[database.md](database.md) before removing it.
