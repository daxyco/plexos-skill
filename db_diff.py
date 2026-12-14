"""Compare two PLEXOS input databases (.xml) table by table, row by row.

    python db_diff.py <before.xml> <after.xml> [--exact] [--show N]
    python db_diff.py --selftest

Rows are compared as whole records, in any order (ids included), so the output says per table how many records
were lost and how many are new, with examples. By default numbers are compared as numbers (0 = 0.0) and empty fields
are ignored, which hides pure formatting changes (e.g. after a plexosdb round trip); --exact compares the texts.
Use it after every database edit: the only differences should be the ones the edit meant to make.
Standard library only. Exit code 1 if any table differs.
"""
import argparse
import sys
import xml.etree.ElementTree as ET
from collections import Counter


def norm(v, exact):
    v = (v or "").strip()
    if exact:
        return v
    try:
        return str(int(v))  # ids and uids stay exact (uids exceed float precision)
    except ValueError:
        pass
    try:
        f = float(v)
        return str(int(f)) if f.is_integer() else repr(f)
    except (ValueError, OverflowError):
        return v


def tables(root, exact):
    res = {}
    for el in root:
        row = tuple(sorted((c.tag.split("}")[-1], norm(c.text, exact)) for c in el if exact or (c.text or "").strip()))
        res.setdefault(el.tag.split("}")[-1], Counter())[row] += 1
    return res


def diff(a_root, b_root, exact=False, show=3, out=print):
    a, b = tables(a_root, exact), tables(b_root, exact)
    differing = []
    for tag in sorted(set(a) | set(b)):
        ca, cb = a.get(tag, Counter()), b.get(tag, Counter())
        if ca == cb:
            out(f"same  {tag:24s} {sum(ca.values()):>10,}")
            continue
        differing.append(tag)
        lost, new = ca - cb, cb - ca
        out(f"DIFF  {tag:24s} {sum(ca.values()):>10,} -> {sum(cb.values()):,}   lost {sum(lost.values()):,}, new {sum(new.values()):,}")
        for label, rows in (("lost", lost), ("new ", new)):
            for r in list(rows)[:show]:
                out(f"      {label}: {dict(r)}")
    return differing


def selftest():
    a = ET.fromstring("<d><t_data><data_id>1</data_id><value>0</value><uid>5</uid></t_data>"
                      "<t_object><object_id>2</object_id><name>G1</name><description></description></t_object>"
                      "<t_config><element>Dynamic</element><value>-1</value></t_config></d>")
    b = ET.fromstring("<d><t_object><object_id>2</object_id><name>G1</name></t_object>"
                      "<t_data><data_id>1</data_id><value>0.0</value><uid>5</uid></t_data>"
                      "<t_config><element>Dynamic</element><value>1</value></t_config></d>")
    quiet = lambda *_: None
    assert diff(a, b, out=quiet) == ["t_config"]                                  # formatting ignored, real change found
    assert diff(a, b, exact=True, out=quiet) == ["t_config", "t_data", "t_object"]
    assert diff(a, a, out=quiet) == []
    print("selftest OK")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("before", nargs="?")
    ap.add_argument("after", nargs="?")
    ap.add_argument("--exact", action="store_true", help="compare texts (0 differs from 0.0, empty fields count)")
    ap.add_argument("--show", type=int, default=3, help="examples per table and direction")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        selftest()
        sys.exit(0)
    if not (a.before and a.after):
        ap.error("give two xml files")
    d = diff(ET.parse(a.before).getroot(), ET.parse(a.after).getroot(), a.exact, a.show)
    print(f"\n{len(d)} table(s) differ" + (f": {', '.join(d)}" if d else ""))
    sys.exit(1 if d else 0)
