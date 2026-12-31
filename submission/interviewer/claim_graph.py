"""Navigable claim -> source -> answer graph for report consumers."""
from . import evidence as ev
from .questions import one_line


def build(prep, dialogue):
    checker = prep["checker"]
    nodes, edges, source_ids = [], [], {}

    def source(item):
        key = ev.key(item)
        if key not in source_ids:
            sid = "source:%d" % (len(source_ids) + 1)
            source_ids[key] = sid
            nodes.append({"id": sid, "type": item["type"], "label": _label(item), "evidence": item})
        return source_ids[key]

    for p in prep["projects"]:
        pid = "project:%s" % p.name
        nodes.append({"id": pid, "type": "project", "label": p.name})
        for i, claim in enumerate(p.claims):
            cid = "claim:%s:%d" % (p.name, i + 1)
            nodes.append({
                "id": cid, "type": "claim", "project": p.name,
                "label": one_line(claim["claim"], 150), "status": claim["status"],
                "note": claim["note"]
            })
            edges.append({"from": pid, "to": cid, "relation": "has claim"})
            for item in checker.clean(claim["evidence"]):
                edges.append({"from": cid, "to": source(item), "relation": "cites"})
    for t in dialogue.turns:
        if not t.get("answer"):
            continue
        tid = "answer:%d" % t["turn"]
        nodes.append({
            "id": tid, "type": "answer", "project": t["project"],
            "label": "Turn %d: %s" % (t["turn"], one_line(t["answer"], 120)),
            "status": t.get("label")
        })
        if t["project"]:
            edges.append({"from": "project:%s" % t["project"], "to": tid, "relation": "discussed in"})
            for item in checker.clean(t.get("evidence", [])) + t.get("judgement", {}).get("evidence", []):
                edges.append({"from": tid, "to": source(item), "relation": "cites"})
    return {"nodes": nodes, "edges": edges}


def _label(item):
    kind = item["type"]
    if kind == "code":
        return "%s:%d-%d" % (item["path"], item["start_line"], item["end_line"])
    if kind == "commit":
        return "commit %s" % item["commit"][:8]
    if kind == "answer":
        return "answer turn %d" % item["turn"]
    return one_line(item.get("quote", kind), 100)