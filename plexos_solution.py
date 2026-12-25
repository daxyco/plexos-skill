"""Read results straight from a PLEXOS solution zip, without the PLEXOS API.

A solution zip holds an XML index ("Model X Solution.xml") and the raw values ("t_data_<period type>.BIN",
little-endian float64). For every series the index gives (key -> membership, property, phase, period type) and
(key -> byte position, length, period offset). This module reproduces what the PLEXOS API's QueryToCSV writes,
followed by pandas.read_csv: same columns in the same order, same row order, values written with 15 significant
digits (as the API does) and parsed back, the same date text and the same column dtypes. Any
code built on API exports therefore gets exactly the numbers it got from the API.

Each zip is read once: the index is parsed with regular expressions and the needed byte ranges of the BIN files
are collected in a single forward pass (decompression is the main cost, so every series a report needs should be
requested up front with prefetch()).
"""
import html
import io
import re
import zipfile
from datetime import datetime

import numpy as np
import pandas as pd

PHASES = {"LT": 1, "PASA": 2, "MT": 3, "ST": 4}
PERIODS = {"Interval": 0, "Month": 3, "FiscalYear": 4}
# QueryToCSV writes the columns in this fixed order whatever SetSelectedColumns lists
COLUMN_ORDER = ["model_name", "parent_class_id", "parent_id", "parent_name", "collection_id", "collection_name",
                "category_id", "category_name", "category_rank", "child_id", "child_name", "property_id",
                "property_name", "band_id", "timeslice_name", "sample_name", "_date", "period_id", "value",
                "unit_id", "unit_name", "interval_id", "phase_id", "phase_name", "period_value"]


def api_date_text(dt, fmt):
    """Date text as the PLEXOS API writes it under the Windows regional setting in use.
    fmt "12h": dd/MM/yyyy h:mm:ss tt (en-US with dd/MM/yyyy, the laptop); "24h": dd/MM/yyyy HH:mm:ss."""
    if fmt == "24h":
        return dt.strftime("%d/%m/%Y %H:%M:%S")
    h = dt.hour % 12 or 12
    return f"{dt:%d/%m/%Y} {h}:{dt:%M:%S} {'AM' if dt.hour < 12 else 'PM'}"


def api_number_text(a):
    """Values as the API's CSV writes them: .NET Double.ToString(), i.e. 15 significant digits."""
    return np.char.mod("%.15G", a)


class Solution:
    def __init__(self, zip_path, date_format="12h"):
        self.path = str(zip_path)
        self.date_format = date_format
        self.z = zipfile.ZipFile(self.path)
        xml_name = [n for n in self.z.namelist() if n.endswith(" Solution.xml")]
        assert len(xml_name) == 1, f"no solution index in {self.path}"
        self._parse_index(self.z.read(xml_name[0]).decode("utf-8"))
        self._cache = {}          # (period_type, position, length) -> np.ndarray (raw values)
        self._rounded = {}        # same key -> (values as read back from the API's CSV text, int-like flag)
        self._date_cache = {}

    # ------------------------------------------------------------------ index
    @staticmethod
    def _table(x, name, fields):
        """All rows of one XML table as a list of tuples (fields must be in file order)."""
        inner = r"\s*".join(rf"<{f}>(.*?)</{f}>" if f != "*" else r"(?:<[^>]+>[^<]*</[^>]+>|<[^>]+/>)\s*" for f in fields)
        return re.findall(rf"<{name}>\s*{inner}", x, re.S)

    def _parse_index(self, x):
        def rows(name):
            """Generic (slower) parser for small tables: list of dicts."""
            out = []
            for block in re.findall(rf"<{name}>(.*?)</{name}>", x, re.S):
                d = {k: html.unescape(v) for k, v in re.findall(r"<(\w+)>([^<]*)</\1>", block)}
                d.update({k: "" for k in re.findall(r"<(\w+)\s*/>", block)})
                out.append(d)
            return out

        self.classes = {r["class_id"]: r["name"] for r in rows("t_class")}
        self.categories = {r["category_id"]: r for r in rows("t_category")}
        self.objects = {r["object_id"]: r for r in rows("t_object")}
        # partial models (e.g. only one region in service) list collections of classes they do not write: skip those
        self.collections = {r["collection_id"]: r for r in rows("t_collection") if r["parent_class_id"] in self.classes}
        self.properties = {r["property_id"]: r for r in rows("t_property")}
        self.units = {r["unit_id"]: r["value"] for r in rows("t_unit")}
        self.memberships = {r["membership_id"]: r for r in rows("t_membership")}
        self.model_name = rows("t_model")[0]["name"]
        self.year_ending = {r["fiscal_year_id"]: datetime.fromisoformat(r["year_ending"]) for r in rows("t_period_4")}
        self.month_beginning = {r["month_id"]: datetime.fromisoformat(r["month_beginning"]) for r in rows("t_period_3")}
        # big tables: fixed field order, fast regex
        keys = re.findall(r"<t_key>\s*<key_id>(\d+)</key_id>\s*<membership_id>(\d+)</membership_id>\s*<model_id>\d+</model_id>"
                          r"\s*<phase_id>(\d+)</phase_id>\s*<property_id>(\d+)</property_id>\s*<period_type_id>(\d+)</period_type_id>"
                          r"\s*<band_id>(\d+)</band_id>\s*<sample_id>(\d+)</sample_id>\s*<timeslice_id>(\d+)</timeslice_id>", x)
        kidx = re.findall(r"<t_key_index>\s*<key_id>(\d+)</key_id>\s*<period_type_id>(\d+)</period_type_id>\s*<position>(\d+)</position>"
                          r"\s*<length>(\d+)</length>\s*<period_offset>(\d+)</period_offset>", x)
        assert len(keys) == x.count("<t_key>") and len(kidx) == x.count("<t_key_index>"), "unexpected index layout"
        self.keys = pd.DataFrame(keys, columns=["key_id", "membership_id", "phase_id", "property_id", "period_type_id",
                                                "band_id", "sample_id", "timeslice_id"]).astype("int64")
        self.key_index = pd.DataFrame(kidx, columns=["key_id", "period_type_id", "position", "length", "period_offset"]).astype("int64")
        p0 = re.findall(r"<t_period_0>\s*<interval_id>(\d+)</interval_id>.*?<datetime>([^<]+)</datetime>", x, re.S)
        self.interval_dt = {int(i): datetime.strptime(d, "%d/%m/%Y %H:%M:%S") for i, d in p0}
        self.phase_map = {}
        for ph in (1, 2, 3, 4):
            m = re.findall(rf"<t_phase_{ph}>\s*<interval_id>(\d+)</interval_id>\s*<period_id>(\d+)</period_id>", x)
            self.phase_map[ph] = {int(p): int(i) for i, p in m}      # period_id -> first interval_id
            # several intervals can map to one period; keep the first (lowest) interval for the date
            for i, p in m:
                if int(i) < self.phase_map[ph][int(p)]:
                    self.phase_map[ph][int(p)] = int(i)

    def collection_id(self, name):
        """'SystemRegions' -> id of collection Regions with parent class System (API naming: parent + collection)."""
        hits = [cid for cid, c in self.collections.items()
                if self.classes[c["parent_class_id"]] + c["name"].replace(" ", "") == name]
        assert len(hits) == 1, (name, hits)
        return hits[0]

    def property_id(self, collection_id, name):
        hits = [pid for pid, p in self.properties.items()
                if p["collection_id"] == collection_id and p["name"].replace(" ", "") == name.replace(" ", "")]
        return hits[0] if hits else None

    def objects_in_category(self, class_name, category_name):
        """Same as the API's GetObjectsInCategory (object order of the solution)."""
        cid = [k for k, v in self.classes.items() if v == class_name][0]
        return [o["name"] for o in sorted(self.objects.values(), key=lambda o: int(o["index"]) if o.get("index") else int(o["object_id"]))
                if o["class_id"] == cid and self.categories[o["category_id"]]["name"] == category_name]

    def objects_of_class(self, class_name):
        cid = [k for k, v in self.classes.items() if v == class_name][0]
        return [o["name"] for o in sorted(self.objects.values(), key=lambda o: int(o["index"]) if o.get("index") else int(o["object_id"]))
                if o["class_id"] == cid]

    # ------------------------------------------------------------------ data
    def _select(self, collection, props, period, phase, children):
        cid = self.collection_id(collection)
        pids = [self.property_id(cid, p) for p in props]
        pids = [int(p) for p in pids if p is not None]          # the API ignores properties of other collections
        mems = {int(m): r for m, r in self.memberships.items() if r["collection_id"] == cid}
        if children is not None:
            names = {c.strip() for c in children.split(",") if c.strip()}
            hit = {m: r for m, r in mems.items() if self.objects[r["child_object_id"]]["name"] in names}
            mems = hit or mems          # API quirk: a filter that matches no object returns all objects
        k = self.keys[(self.keys.membership_id.isin(list(mems))) & (self.keys.property_id.isin(pids))
                      & (self.keys.phase_id == PHASES[phase]) & (self.keys.period_type_id == (0 if period == "Interval" else 1))
                      & (self.keys.band_id == 1) & (self.keys.sample_id == 0)]
        k = k.merge(self.key_index[self.key_index.period_type_id == PERIODS[period]][["key_id", "position", "length", "period_offset"]], on="key_id")
        return cid, mems, k

    def prefetch(self, requests):
        """Read every needed series in one forward pass per BIN file. requests: list of _select args."""
        spans = set()
        for collection, props, period, phase, children in requests:
            _, _, k = self._select(collection, props, period, phase, children)
            spans |= {(PERIODS[period], int(p), int(n)) for p, n in zip(k.position, k.length)}
        self._read_spans(spans)

    def _read_spans(self, spans):
        todo = sorted(s for s in spans if s not in self._cache)
        for pt in sorted({s[0] for s in todo}):
            with self.z.open(f"t_data_{pt}.BIN") as f:
                cur = 0
                for _, pos, n in (s for s in todo if s[0] == pt):
                    if pos < cur:                       # overlapping request: reopen (rare)
                        f.seek(0); cur = 0
                    if pos > cur:
                        f.seek(pos)
                    buf = f.read(n * 8)
                    cur = pos + n * 8
                    self._cache[(pt, pos, n)] = np.frombuffer(buf, "<f8")

    def _values(self, span):
        """Series as the API's CSV gives it back: values rounded to 15 significant digits, plus whether every
        value was written without '.'/'E' (then read_csv makes the column int64). Cached per series."""
        hit = self._rounded.get(span)
        if hit is None:
            txt = api_number_text(self._cache[span])
            is_int = not any(("." in t) or ("E" in t) for t in txt)
            # parse with pandas' own CSV float parser: it differs from float() in the last bit for some texts
            parsed = pd.read_csv(io.StringIO("v\n" + "\n".join(txt)), dtype={"v": "float64"})["v"].to_numpy()
            hit = self._rounded[span] = (parsed, is_int)
        return hit

    def _dates(self, pt, phase, offset, n):
        key = (pt, phase, offset, n)
        if key not in self._date_cache:
            if pt == 0:
                pmap = self.phase_map[PHASES[phase]]
                d = [api_date_text(self.interval_dt[pmap[offset + i + 1]], self.date_format) for i in range(n)]
            else:
                stamp = self.month_beginning if pt == 3 else self.year_ending
                d = [api_date_text(stamp[str(offset + i + 1)], self.date_format) for i in range(n)]
            self._date_cache[key] = np.array(d, dtype=object)
        return self._date_cache[key]

    _CSV_SPECIAL = re.compile(r"^(|-?[\d.]+([eE][-+]?\d+)?|#N/A.*|-?1\.#(IND|QNAN)|<NA>|N/A|NA|NULL|NaN|None|n/a|nan|null|-?inf|-?Inf)$")

    def query(self, collection, props, period="Interval", phase="ST", children=None, columns=None):
        """Equivalent of QueryToCSV(...) + pd.read_csv(...). props: property names (API enum style, e.g.
        'NativeLoad' or 'Native Load'); columns: SetSelectedColumns list (None = all columns).
        Fast path builds the frame directly; text columns that read_csv would convert (numbers, NA tokens)
        or an empty result fall back to a real CSV round trip."""
        cid, mems, k = self._select(collection, props, period, phase, children)
        pt = PERIODS[period]
        self._read_spans({(pt, int(p), int(n)) for p, n in zip(k.position, k.length)})
        if len(k) == 0:
            return self._query_csv(cid, mems, k, pt, phase, columns)
        coll = self.collections[cid]
        coll_name = f"{self.classes[coll['parent_class_id']]}.{coll['name']}"
        cols = {c: [] for c in ("parent_name", "collection_name", "category_name", "child_name", "property_name", "_date", "value")}
        all_int = True
        texts = set()
        for row in k.sort_values(["membership_id", "property_id"]).itertuples():
            m = mems[row.membership_id]
            parent, child = self.objects[m["parent_object_id"]], self.objects[m["child_object_id"]]
            prop = self.properties[str(row.property_id)]
            span = (pt, int(row.position), int(row.length))
            vals, is_int = self._values(span)
            all_int &= is_int
            n = len(vals)
            pname = prop["name"] if pt == 0 else (prop["summary_name"] or prop["name"])
            cat = self.categories[child["category_id"]]["name"]
            texts |= {parent["name"], cat, child["name"], pname}
            for c, v in (("parent_name", parent["name"]), ("collection_name", coll_name), ("category_name", cat),
                         ("child_name", child["name"]), ("property_name", pname)):
                cols[c].append(np.full(n, v, dtype=object))
            cols["_date"].append(self._dates(pt, phase, int(row.period_offset), n))
            cols["value"].append(vals)
        if any(self._CSV_SPECIAL.match(t) for t in texts):
            return self._query_csv(cid, mems, k, pt, phase, columns)
        data = {c: np.concatenate(v) for c, v in cols.items()}
        data["value"] = data["value"].astype("int64") if all_int else data["value"]
        keep = [c for c in COLUMN_ORDER if c in data and (columns is None or c in columns)]
        return pd.DataFrame({c: data[c] for c in keep})

    def _query_csv(self, cid, mems, k, pt, phase, columns):
        """Reference implementation: literally write the CSV text and read it back with pandas."""
        coll = self.collections[cid]
        parts = []
        # API order: membership, then property (by id), then period
        for row in k.sort_values(["membership_id", "property_id"]).itertuples():
            m = mems[row.membership_id]
            parent, child = self.objects[m["parent_object_id"]], self.objects[m["child_object_id"]]
            prop = self.properties[str(row.property_id)]
            vals = self._cache[(pt, int(row.position), int(row.length))]
            n = len(vals)
            dates = list(self._dates(pt, phase, int(row.period_offset), n))
            pname = prop["name"] if pt == 0 else (prop["summary_name"] or prop["name"])
            parts.append(pd.DataFrame({
                "parent_name": parent["name"], "collection_name": f"{self.classes[coll['parent_class_id']]}.{coll['name']}", "category_name": self.categories[child["category_id"]]["name"],
                "child_name": child["name"], "property_name": pname, "_date": dates, "value": vals}))
        df = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=["parent_name", "collection_name", "category_name", "child_name", "property_name", "_date", "value"])
        # round-trip through text exactly like QueryToCSV + read_csv
        txt = api_number_text(df["value"].to_numpy(dtype="float64")) if len(df) else np.array([], dtype=str)
        cols = [c for c in COLUMN_ORDER if c in (columns or df.columns) and c in df.columns]
        out = df[cols].copy()
        buf = io.StringIO()
        out.assign(value=txt).to_csv(buf, index=False)
        buf.seek(0)
        return pd.read_csv(buf)
