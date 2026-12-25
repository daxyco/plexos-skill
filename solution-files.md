# PLEXOS solution files

Reading the zip directly is much faster than the PLEXOS API (no pythonnet, no Python 3.12 env, no CSV round trip) and
can match the API's CSV output exactly. Ready-made reader: `plexos_solution.py` in the skill folder (pandas + numpy only).

```python
import sys; sys.path.insert(0, r"%USERPROFILE%\.claude\skills\plexos")   # expand the path
from plexos_solution import Solution
s = Solution(r"...\Model X Solution.zip", date_format="24h")      # parses the index once (~1.5 s for 128k keys)
s.prefetch([("SystemRegions", ["Price"], "Interval", "ST", None),  # all series a job needs, in one pass
            ("SystemGenerators", ["Generation"], "FiscalYear", "ST", None)])
price = s.query("SystemRegions", ["Price"], "Interval", "ST", children="GR00")   # one region, hourly
gen = s.query("SystemGenerators", ["Generation"], "FiscalYear", "ST")           # all generators, yearly
```
`query(collection, props, period="Interval"|"Month"|"FiscalYear", phase="LT"|"PASA"|"MT"|"ST", children="A,B", columns=[...])`
returns the same DataFrame as the API's `QueryToCSV` + `pd.read_csv`: columns parent_name, collection_name,
category_name, child_name, property_name, _date, value (subset via `columns`). Helpers: `objects_of_class("Generator")`,
`objects_in_category("Generator", "Albania")`, `collection_id("SystemRegions")`.
`"Month"` reads t_data_3.BIN, if the model reports by month. Checked: the months of an LT generation add up to the yearly value; not compared with an API export.
Other period types (day, week) need t_data_1/2 and their period tables; they are not implemented.
**LT hourly values** are the sampled hours only (1 day per month: 288 a year). The date shown is the first day that the sample stands for, not the day that was sampled.
Month and year values are already scaled to the full period, so take energy from those.

## What is in the zip
| File | Content |
|---|---|
| `Model <name> Solution.xml` | the index: all tables below (~70 MB) |
| `t_data_0.BIN` | interval (hourly) values, little-endian float64, all series back to back (~800 MB unpacked) |
| `t_data_4.BIN` | fiscal-year values, same format (<1 MB) |
| `Model ( <name> ) Log.txt`, `*Diagnostics.xml`, `PLEXOS_Param.xml`, `id2name.csv` | run log and diagnostics, not needed for values |
Other period types are written only when the model's report settings ask for them (then t_data_1..3 etc.).

## How the index links up
- `t_class` (class_id, name) - `t_collection` (collection_id, parent_class_id, child_class_id, name) -
  `t_object` (object_id, class_id, category_id, name, index) - `t_category` (category_id, name).
- `t_membership` (membership_id, collection_id, parent_object_id, child_object_id): one per parent-child pair.
- `t_property` (property_id, collection_id, **enum_id**, name, summary_name, unit_id, summary_unit_id).
- `t_key` (key_id, membership_id, model_id, phase_id, property_id, **period_type_id**, band_id, sample_id, timeslice_id):
  one per series. period_type_id here is **0 = interval, 1 = summary** (not the BIN number).
- `t_key_index` (key_id, **period_type_id**, position, length, period_offset): where the series sits.
  Here period_type_id **is** the BIN number: 0 -> t_data_0.BIN, 4 -> t_data_4.BIN (fiscal year).
  Values = float64 at byte offset `position`, `length` values (the reader treats `position` as a byte offset).
- Dates: interval series -> `t_phase_<phase_id>` maps period_id -> interval_id (several intervals can share a period;
  take the lowest) -> `t_period_0.datetime` (text `dd/MM/yyyy HH:mm:ss`); value i has period_id `period_offset + i + 1`.
  Fiscal-year series -> `t_period_4.year_ending` for fiscal_year_id `period_offset + i + 1`.
- Phases: LT 1, PASA 2, MT 3, ST 4. Normal results: band_id 1, sample_id 0.
- Do not assume 8760: read the length from the key index. One yearly model had series of 8,760 (ST), 8,784 and 2,544
  values, while t_period_0 listed 8,784 intervals.

## Names and IDs (where time gets lost)
- Collection as the API names it = parent class + collection name without spaces: `SystemRegions`, `SystemGenerators`,
  `GeneratorFuels`; the output column shows `System.Regions`. The child class alone is ambiguous.
- The API's `Query()` takes the property's **enum_id** (relative, per collection), not `property_id` from t_property
  (e.g. Regions: Load enum 1 / property_id 966, Price enum 72 / property_id 1037). Absolute IDs only work by coincidence.
- Yearly (summary) series use `summary_name` and `summary_unit_id` (e.g. Generation in GWh instead of MW).
- Names in the XML are entity-escaped: always `html.unescape` (`&amp;` in object names broke matching).
- Property names in the API enum style have no spaces (`NativeLoad`); compare with spaces removed.

## Matching an API/CSV export exactly
- The API's CSV writes values with 15 significant digits (`%.15G`, .NET Double.ToString()); read them back with
  **pandas' own CSV parser**: Python's `float()` differs in the last bit for some texts.
- A column whose texts have no `.` or `E` becomes int64 after read_csv; text columns that look like numbers or NA tokens
  get converted too. The reader falls back to a real CSV round trip in those cases.
- Date text depends on the Windows regional setting of the machine that ran the export: `01/01/2030 12:00:00 AM` (12h)
  vs `01/01/2030 00:00:00` (24h). Same numbers, different text; choose with `date_format`.
- Row order: by membership, then property id, then period. Column order of QueryToCSV is fixed (`COLUMN_ORDER`),
  whatever order SetSelectedColumns used.
- API quirk: a child-name filter that matches no object returns **all** objects (the reader copies this). Check names.
- Properties that do not belong to the queried collection are silently ignored.

## Speed
- Decompressing t_data_0.BIN is the main cost: open each zip once, request every series up front (`prefetch`),
  read byte ranges in one forward pass. Parse the big index tables (t_key, t_key_index) with fixed-order regexes.
- Run several solution files in parallel processes; memory per process stays moderate because only the needed
  ranges are kept.

## Before reading
- A solution zip must open and pass `zipfile.ZipFile(p).testzip()`. Downloads from PLEXOS Cloud can come without their
  first 100 MiB (see cloud.md); such a file has no usable t_data_0.BIN.
- Validate a new reader or report against an API/notebook export at tolerance 0 on one solution before trusting it.
