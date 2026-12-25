# PLEXOS input databases (.xml)

Safety rules: see SKILL.md. For databases they mean: **never edit the user's file**. Edit a copy, back up first,
show the plan (dry run) before writing, and diff the result against the source afterwards.

The input database is one XML file (namespace `http://tempuri.org/MasterDataSet.xsd`), a dump of the tables below,
one element per record. PLEXOS Desktop and PLEXOS Cloud both read and write it; in the cloud it is a "changeset"
of a study (see cloud.md for getting and pushing it).

## How the tables link up
| Table | Key fields | What it holds |
|---|---|---|
| `t_class` | class_id, name | Generator, Region, Node, Line, Battery, Reserve, Scenario, Model, Horizon, ... System is class 1 |
| `t_object` | object_id, class_id, category_id, name, GUID, description | every object, including scenarios, models and horizons. The System object is object_id 1 |
| `t_category` | category_id, class_id, rank, name | folder per class in the tree; `-` is the default |
| `t_collection` | collection_id, parent_class_id, child_class_id, name | allowed parent-child relations (System.Generators, Generator.Nodes, Model.Scenarios, ...) |
| `t_membership` | membership_id, collection_id, parent_object_id, child_object_id (+ both class ids) | one per parent-child pair. Every object has one membership under System (parent_object_id 1) |
| `t_property` | property_id, collection_id, name, unit_id, default_value | properties are defined **per collection**, not per class |
| `t_data` | data_id, membership_id, property_id, value, uid | one property value. Hangs on a membership, never on an object directly |
| `t_tag` | data_id, object_id | links a data row to a **scenario** object: the value only applies in models that include that scenario |
| `t_date_from`, `t_date_to` | data_id, date | validity period of a data row (`2040-01-01T00:00:00`) |
| `t_band` | data_id, band_id | band of a multi-band value |
| `t_text` | data_id, class_id, value | file names, expressions and other text attached to a data row (data files, variables) |
| `t_memo_data` | data_id, value | memo text |
| `t_attribute`, `t_attribute_data` | object_id, attribute_id, value | object attributes: model settings, random seed, coordinates, ... |
| `t_config` | element, value | database-level settings (version, `Validated`, `Dynamic`, ...) |
| `t_report`, `t_property_report` | | what a model writes to the solution |

Reading a value: object -> its membership (usually under System) -> `t_data` rows with that membership_id and the
property_id of that collection's property -> for each row its dates, band, text and scenario tags.
A data row **without** a tag applies in every model; a tagged row applies only where the scenario is in the model.

## Models and scenarios
- A model is an object of class Model. Its memberships (model as parent) list its horizon, its settings objects
  (Performance, Production, Transmission, ...), and its **scenarios** (collection `Model.Scenarios`).
- A scenario only acts if the model has it. Before changing a scenario, list the models that use it.
- Copying a model = new Model object + a copy of each of its memberships (as parent and as child) + a copy of its
  `t_attribute_data` rows (random seed and run settings live there: forgetting them changes results).

## Behaviour that cost time
- `Units = 0` on a Region (System.Regions) drops the region's nodes, lines, generators and batteries with it:
  a whole region can be switched off with one tagged data row.
- Battery input `Capacity` is energy (MWh), `Max Power` is power (MW). In the solution the same pair is
  `Installed Capacity` (MWh) and `Generation Capacity` (MW).
- Real databases contain **duplicate uids** in t_data (one had 1,658). Check only that the uids you add are new
  and unique; do not "fix" the existing ones.
- Names are entity-escaped in the XML (`&amp;`). Compare after `html.unescape` or via an XML parser.
- Data rows tagged with a scenario that no model uses are dead (e.g. a scenario called "Ignore"); they still show
  up in a diff.
- `t_config` `Validated` flips between -1 and 0 when PLEXOS (or the cloud) validates or a script edits the file.

- **Scenario conflicts:** the scenario with the higher `Read Order` wins. If two scenarios have dated rows for the same property, write all dates again in
  the winning scenario, so that nothing depends on how PLEXOS mixes them.
- **Bands add up for some properties.** A new value in band 1 does not replace an old value in band 2 (seen with forced outage rates). Check the band of the old row.
- **Variables** are linked through `t_tag` too, with an `action_id` (1 = multiply). When a row is copied, copy its variable tag, or the value loses its index.
- **Timeslices and data files** are in `t_text`, with the class_id of the class (Timeslice, Data File).
- `Date To` on the same day as the `Date From` of the next row works (0 until 1 June, new value from 1 June).
- A property can be hidden in the user's window (`is_enabled` false in `t_property`) and still act. PLEXOS switches it on when the user saves.
- **Users edit the database in the PLEXOS window.** Always start from their current file, never rebuild it from older versions. After such a save
  numbers look different (150.0 becomes 150); `db_diff.py` ignores that and shows only the real edits.

## Editing a database safely (the workflow)
1. **Copy, never in place**: the script takes `<source.xml> <copy.xml>`, refuses if the copy exists, copies with
   `shutil.copy2` and checks the bytes are equal before editing. Keep a dated backup of the source as well.
2. **Dry run first**: without `--go` the script only prints what it would add or change. Show it to the user.
3. **Write minimal changes**: append new records as text blocks after the last record of each table and change
   values by data_id, instead of re-serialising the whole tree with ElementTree. The rest of the file stays
   byte-identical (BOM, line endings, number formats), which keeps diffs small and PLEXOS happy. New ids = max + 1
   per table; new GUIDs with `uuid.uuid4()`. Parse the result once (`ET.fromstring`) before writing.
4. **Changelog**: write `<copy>_changelog.csv` (object, property, value, scenario, action) next to the copy,
   never inside a cloud study folder (it would be pushed with the database).
5. **Diff**: `python db_diff.py <source.xml> <copy.xml>` must show only the intended new or changed records.
6. **Test**: open the copy in PLEXOS (or run one short model) before running everything on it.

7. **Changelog for the user**: old value, new value, scenario, date and source of every change, built from the diff of the two files and not from the
   script's own log. Flag large changes (for example over 30%) and check them a second way.

`db_writer.py` does steps 1 and 3 (examples at the top of the file, self-check with `--selftest <db.xml>`). It only adds rows: a changed value is a new row
in a scenario with a higher Read Order. The pattern inside:
```python
NS = "{http://tempuri.org/MasterDataSet.xsd}"
def rows(root, t):
    return [{c.tag.replace(NS, ""): (c.text or "") for c in e} for e in root.findall(NS + t)]
def block(table, fields):   # one new record as text, appended after the last </table>
    return f"  <{table}>\n" + "".join(f"    <{k}>{v}</{k}>\n" for k, v in fields) + f"  </{table}>\n"
```

## db_diff.py
`python db_diff.py <before.xml> <after.xml> [--exact] [--show N]` compares every table record by record (order-free)
and prints per table how many records were lost and added, with examples. By default `0` = `0.0` and empty fields
are ignored; `--exact` compares the raw texts. Exit code 1 if anything differs. `--selftest` checks the tool itself.

## plexosdb (library and MCP server)
[plexosdb](https://github.com/NatLabRockies/plexosdb) (BSD-3, NREL) loads the XML into an in-memory SQLite database
with a Python API for querying and editing, and writes it back to XML. It also has an MCP server that lets
Claude query a database directly with tools such as `list_models`, `list_scenarios_by_model`,
`get_object_properties` and `query_readonly`.

- Library: `pip install plexosdb` (on PyPI). `PlexosDB.from_xml(path)` / `db.to_xml(new_path)`. Loading a
  42k-data-row database takes ~2.5 s.
- MCP server: **not on PyPI**; run it from the repo, pinned to a tested commit, read-only:
  ```json
  {"mcpServers": {"plexosdb": {"command": "uvx", "args": ["--from",
    "git+https://github.com/NatLabRockies/plexosdb@0bb8a1e33a3204bef295c853a963620e7525dd40#subdirectory=src/plexosdb-mcp",
    "plexosdb-mcp", "--read-only"]}}}
  ```
  Put it in the project's `.mcp.json` (that folder only) or in `mcpServers` of `%USERPROFILE%\.claude.json`
  (all projects). Needs [uv](https://docs.astral.sh/uv/). Claude Code starts and stops it with each session; one
  database is open at a time (`open_xml_session` replaces the previous one). Check: `uvx --from <same> plexosdb-mcp health`.
- `--read-only` removes the edit tools **and** `save_xml`/`to_csv`: it cannot write any file. Edits go through
  scripts (the workflow above), or, per task and on the user's say-so, a server started without `--read-only`.
- Round trip tested (from_xml -> to_xml, commit above): every table equal except number formatting (`0` -> `0.0`),
  empty descriptions dropped, and `t_config Dynamic` -1 -> 1 (meaning unknown). A plexosdb-written file has not
  been run in PLEXOS yet: diff it and test one model before using it for real runs.
