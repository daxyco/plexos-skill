"""Adds records to a copy of a PLEXOS input database (.xml) as text blocks. Existing records are never changed or removed.

    from db_writer import DB
    db = DB('source.xml')
    db.scenario('My scenario', 'what it does', like='An existing scenario', order=1010)      # later puts are tagged with it
    db.put('Generator', 'New PV', 'Max Units Built', 50)
    db.put('Constraint', 'Limit', 'RHS', [(None, 0, None, '2029-06-01'), ('2029-06-01', 1e30)])      # (from, value, timeslice, to)
    db.put('Constraint', 'Limit', 'Generation Coefficient', 1, on=('Generator', 'New PV', 'Constraints'))      # data on a link
    db.model('New model', 'Existing model', out=[], inn=['My scenario'])
    db.save('copy.xml')      # refuses to overwrite

Changing a value = adding a row in a scenario with a higher Read Order; check that the old row is in the same band.
Self-check on any database: python db_writer.py --selftest <db.xml>. Standard library only."""
import collections, html, os, random, sys, tempfile, uuid, xml.etree.ElementTree as ET
NS = '{http://tempuri.org/MasterDataSet.xsd}'
PLURAL = {'Battery': 'Batteries', 'LT Plan': 'LT Plan'}
class DB:
    def __init__(s, src, seed=2026):
        s.raw = open(src, 'rb').read().decode('utf-8'); T = s.T = collections.defaultdict(list)
        for e in ET.fromstring(s.raw.encode('utf-8')): T[e.tag.replace(NS, '')].append({c.tag.replace(NS, ''): c.text or '' for c in e})
        s.cid = {c['name']: c['class_id'] for c in T['t_class']}; s.cname = {v: k for k, v in s.cid.items()}
        s.obj = {(s.cname[o['class_id']], o['name']): o for o in T['t_object']}; s.byid = {o['object_id']: o for o in T['t_object']}
        s.col = {(s.cname[c['parent_class_id']], c['name']): c['collection_id'] for c in T['t_collection']}; s.prop = {(p['collection_id'], p['name']): p['property_id'] for p in T['t_property']}
        s.sys = next(o['object_id'] for o in T['t_object'] if o['class_id'] == s.cid['System']); s.att = {(s.cname[a['class_id']], a['name']): a['attribute_id'] for a in T['t_attribute']}
        s.mem = {(m['parent_object_id'], m['collection_id'], m['child_object_id']): m['membership_id'] for m in T['t_membership']}; s.links = list(T['t_membership'])
        s.nid = {k: max((int(r[f]) for r in T[t]), default=0) for k, t, f in (('o', 't_object', 'object_id'), ('m', 't_membership', 'membership_id'), ('d', 't_data', 'data_id'))}
        s.uids = {r['uid'] for r in T['t_data']}; s.new = collections.defaultdict(list); s.rnd = random.Random(seed); s.notes = {}; s.sc = None; s.guids = {o.get('GUID') for o in T['t_object']}
        s.sub = {t: collections.defaultdict(list) for t in ('t_tag', 't_date_from', 't_date_to', 't_band', 't_text')}
        for t in s.sub:
            for r in T[t]: s.sub[t][r['data_id']].append(r)
        s.data = collections.defaultdict(list)
        for r in T['t_data']: s.data[r['membership_id']].append(r)
    def _next(s, k): s.nid[k] += 1; return str(s.nid[k])
    def _add(s, t, **f): s.new[t].append(f'  <{t}>\r\n' + ''.join(f'    <{k}>{html.escape(str(v), quote=False)}</{k}>\r\n' if v != '' else f'    <{k} />\r\n' for k, v in f.items()) + f'  </{t}>\r\n')
    def _uid(s):
        while (u := str(s.rnd.getrandbits(62))) in s.uids: pass
        s.uids.add(u); return u
    def id(s, c, n): return s.obj[(c, n)]['object_id']
    def link(s, pc, p, col, cc, c, note=''):
        """membership parent.collection -> child; returns its id (existing or new)"""
        pi, ci = s.sys if pc == 'System' else s.id(pc, p), s.id(cc, c); k = (pi, s.col[(pc, col)], ci)
        if k not in s.mem:
            m = s.mem[k] = s._next('m'); r = dict(membership_id=m, parent_class_id=s.cid[pc], parent_object_id=pi, collection_id=k[1], child_class_id=s.cid[cc], child_object_id=ci); s._add('t_membership', **r); s.links.append(r); s.notes['m' + m] = note
        return s.mem[k]
    def create(s, c, n, category_like, note='', attrs=None):
        assert (c, n) not in s.obj, (c, n); i = s._next('o'); cat = s.obj[(c, category_like)]['category_id']
        s.obj[(c, n)] = s.byid[i] = dict(object_id=i, class_id=s.cid[c], name=n, category_id=cat); s._add('t_object', object_id=i, class_id=s.cid[c], name=n, category_id=cat, description=note, GUID=s.guid()); s.notes['o' + i] = note
        s.link('System', '', PLURAL.get(c, c + 's'), c, n)
        for a, v in (attrs or {}).items(): s._add('t_attribute_data', object_id=i, attribute_id=s.att[(c, a)], value=v); s.T['t_attribute_data'].append(dict(object_id=i, attribute_id=s.att[(c, a)], value=str(v)))
        return i
    def guid(s):   # never reuse an ID of the source: PLEXOS Cloud refuses the database
        while (g := str(uuid.UUID(int=s.rnd.getrandbits(128), version=4))) in s.guids: pass
        s.guids.add(g); return g
    def attrs(s, c, n): return {a['name']: r['value'] for r in s.T['t_attribute_data'] if r['object_id'] == s.id(c, n) for a in s.T['t_attribute'] if a['attribute_id'] == r['attribute_id']}
    def copy_links(s, c, like, n, skip=lambda col, other: False, note=''):
        """gives object n the non-System links of object 'like', with the data on them"""
        a = s.id(c, like); cn = {v: k for k, v in s.col.items()}
        for m in list(s.links):
            if a not in (m['parent_object_id'], m['child_object_id']) or m['parent_object_id'] == s.sys: continue
            up = m['child_object_id'] == a; o = s.byid[m['parent_object_id'] if up else m['child_object_id']]; pc, col = cn[m['collection_id']]
            if skip(col, o['name']): continue
            k = s.link(pc, o['name'] if up else n, col, c if up else s.cname[o['class_id']], n if up else o['name'], note)
            for r in s.data.get(m['membership_id'], []):
                d = s._next('d'); s._add('t_data', data_id=d, membership_id=k, property_id=r['property_id'], value=r['value'], uid=s._uid()); s.notes['d' + d] = ('Copied from ' + like, '', '')
                for t in s.sub:
                    for x in s.sub[t][r['data_id']]: s._add(t, **{**x, 'data_id': d})
    def put(s, c, n, prop, rows, basis='', src='', how='', var=None, band=None, on=None, tag=True, file=None):
        """rows: value, or list of (date from or None, value[, timeslice[, date to]]). on=(parent class, parent, collection) for data on a link."""
        pc, p, col = on or ('System', '', PLURAL.get(c, c + 's')); m = s.link(pc, p, col, c, n); pid = s.prop[(s.col[(pc, col)], prop)]
        for r in rows if isinstance(rows, list) else [(None, rows)]:
            when, v, ts, to = (*r, None, None)[:4]; d = s._next('d'); s._add('t_data', data_id=d, membership_id=m, property_id=pid, value=v, uid=s._uid()); s.notes['d' + d] = (basis, src, how)
            if tag: s._add('t_tag', data_id=d, object_id=s.id('Scenario', s.sc))
            if var: s._add('t_tag', data_id=d, object_id=s.id('Variable', var), action_id=1)
            if when: s._add('t_date_from', data_id=d, date=when + 'T00:00:00')
            if to: s._add('t_date_to', data_id=d, date=to + 'T00:00:00')
            if band and band > 1: s._add('t_band', data_id=d, band_id=band)
            if file: s._add('t_text', data_id=d, class_id=s.cid['Data File'], value=file)
            if ts: s._add('t_text', data_id=d, class_id=s.cid['Timeslice'], value=ts)
    def scenario(s, n, note, like, order=1010): s.create('Scenario', n, like, note, {'Read Order': order}); s.sc = n      # like: existing scenario, gives the category
    def model(s, n, like, out, inn, swap=None, note=''):
        """copy of a model with scenarios taken out or put in, and settings objects replaced (swap = {class: object})"""
        s.create('Model', n, like, note, s.attrs('Model', like)); a = s.id('Model', like); done = set(); cn = {v: k for k, v in s.col.items()}
        for m in list(s.links):
            if m['parent_object_id'] != a: continue
            o = s.byid[m['child_object_id']]; c = s.cname[o['class_id']]
            if c == 'Scenario' and o['name'] in out: done.add(o['name']); continue
            s.link('Model', n, cn[m['collection_id']][1], c, (swap or {}).get(c, o['name']))
        assert done == set(out), set(out) - done
        for x in inn: s.link('Model', n, 'Scenarios', 'Scenario', x)
    def save(s, dst):
        out = s.raw
        for t, b in s.new.items(): i = out.rfind(f'</{t}>'); i = out.index('\n', i) + 1 if i >= 0 else out.rindex('</'); out = out[:i] + ''.join(b) + out[i:]
        ET.fromstring(out.encode('utf-8'))
        with open(dst, 'xb') as f: f.write(out.encode('utf-8'))
        return {k: len(v) for k, v in s.new.items()}
if __name__ == '__main__':
    assert sys.argv[1:2] == ['--selftest'] and len(sys.argv) == 3, __doc__
    a = DB(sys.argv[2]); like = {c: next(n for k, n in a.obj if k == c) for c in ('Scenario', 'Model', 'Generator')}; out = os.path.join(tempfile.mkdtemp(), 'copy.xml')
    a.scenario('selftest scenario', 'test & check', like['Scenario']); a.put('Generator', like['Generator'], 'Units', [(None, 0, None, '2029-06-01'), ('2029-06-01', 1)]); a.model('selftest model', like['Model'], [], ['selftest scenario']); a.save(out)
    b = DB(out); m = b.mem[b.sys, b.col['System', 'Generators'], b.id('Generator', like['Generator'])]; new = [r for r in b.data[m] if int(r['data_id']) > a.nid['d'] - 2]
    assert [r['value'] for r in new] == ['0', '1'] and b.sub['t_date_to'][new[0]['data_id']] and b.sub['t_date_from'][new[1]['data_id']] and len(b.T['t_data']) == len(a.T['t_data']) + 2
    assert b.attrs('Model', 'selftest model') == b.attrs('Model', like['Model']) and (b.id('Model', 'selftest model'), b.col['Model', 'Scenarios'], b.id('Scenario', 'selftest scenario')) in b.mem
    os.remove(out); print('ok')
