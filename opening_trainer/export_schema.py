"""Prüfung von Theorieanalyse-Exporten (Auftrag 4, ergänzende Red-Team-Abnahme).

1. ``validate_schema(doc)`` — gegen ``data/theory-export-v1.schema.json`` (JSON Schema
   2020-12). Eigener, kleiner Validator für die dort benutzten Schlüsselwörter
   ($ref, type, enum, const, properties, required, additionalProperties, items,
   minItems, minLength, minimum, maximum, pattern, oneOf, anyOf) — keine neue
   Abhängigkeit im App-Paket. Unbekannte Schlüsselwörter im Schema -> Fehler
   (damit das Schema nie stillschweigend mehr verspricht, als geprüft wird).
2. ``consistency_problems(doc)`` — mathematische Konsistenz der Zähler und
   referenzielle Integrität aller Stellungskennungen.
3. ``check_export(doc)`` = beides.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

SCHEMA_FILE = "theory-export-v1.schema.json"
_KNOWN = {"$schema", "$id", "$ref", "$defs", "title", "description", "type", "enum", "const",
          "properties", "required", "additionalProperties", "items", "minItems", "minLength",
          "minimum", "maximum", "pattern", "oneOf", "anyOf"}
_TYPES = {
    "object": lambda v: isinstance(v, dict),
    "array": lambda v: isinstance(v, list),
    "string": lambda v: isinstance(v, str),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "boolean": lambda v: isinstance(v, bool),
    "null": lambda v: v is None,
}


def schema_path() -> Path:
    cands = []
    if getattr(sys, "_MEIPASS", None):
        cands.append(Path(sys._MEIPASS) / "opening_trainer" / "data" / SCHEMA_FILE)
    cands.append(Path(__file__).parent / "data" / SCHEMA_FILE)
    for p in cands:
        if p.exists():
            return p
    return cands[-1]


def load_schema() -> dict:
    return json.loads(schema_path().read_text(encoding="utf-8"))


def _resolve(root: dict, ref: str) -> dict:
    if not ref.startswith("#/"):
        raise ValueError(f"nur lokale $ref unterstützt: {ref}")
    node = root
    for part in ref[2:].split("/"):
        node = node[part]
    return node


def _validate(inst, sch: dict, root: dict, path: str, errs: list) -> None:
    unknown = set(sch) - _KNOWN
    if unknown:
        raise ValueError(f"Schema-Schlüsselwort nicht unterstützt: {sorted(unknown)} bei {path}")
    if "$ref" in sch:
        _validate(inst, _resolve(root, sch["$ref"]), root, path, errs)
    if "type" in sch:
        types = sch["type"] if isinstance(sch["type"], list) else [sch["type"]]
        if not any(_TYPES[t](inst) for t in types):
            errs.append(f"{path}: Typ {type(inst).__name__} statt {types}")
            return
    if "const" in sch and inst != sch["const"]:
        errs.append(f"{path}: {inst!r} ≠ {sch['const']!r}")
    if "enum" in sch and inst not in sch["enum"]:
        errs.append(f"{path}: {inst!r} nicht in {sch['enum']}")
    if isinstance(inst, str):
        if "minLength" in sch and len(inst) < sch["minLength"]:
            errs.append(f"{path}: zu kurz")
        if "pattern" in sch and not re.search(sch["pattern"], inst):
            errs.append(f"{path}: {inst!r} passt nicht zu {sch['pattern']}")
    if _TYPES["number"](inst):
        if "minimum" in sch and inst < sch["minimum"]:
            errs.append(f"{path}: {inst} < {sch['minimum']}")
        if "maximum" in sch and inst > sch["maximum"]:
            errs.append(f"{path}: {inst} > {sch['maximum']}")
    if isinstance(inst, dict):
        props = sch.get("properties", {})
        for k in sch.get("required", []):
            if k not in inst:
                errs.append(f"{path}: Pflichtfeld »{k}« fehlt")
        for k, v in inst.items():
            if k in props:
                _validate(v, props[k], root, f"{path}.{k}", errs)
            elif sch.get("additionalProperties", True) is False:
                errs.append(f"{path}: unerwartetes Feld »{k}«")
            elif isinstance(sch.get("additionalProperties"), dict):
                _validate(v, sch["additionalProperties"], root, f"{path}.{k}", errs)
    if isinstance(inst, list):
        if "minItems" in sch and len(inst) < sch["minItems"]:
            errs.append(f"{path}: weniger als {sch['minItems']} Einträge")
        if "items" in sch:
            for i, v in enumerate(inst):
                _validate(v, sch["items"], root, f"{path}[{i}]", errs)
    for kw in ("oneOf", "anyOf"):
        if kw in sch:
            ok = 0
            for sub in sch[kw]:
                e: list = []
                _validate(inst, sub, root, path, e)
                ok += not e
            if (kw == "oneOf" and ok != 1) or (kw == "anyOf" and ok == 0):
                errs.append(f"{path}: {kw} nicht erfüllt ({ok} passende Varianten)")


def validate_schema(doc: dict, schema: dict | None = None) -> list[str]:
    schema = schema or load_schema()
    errs: list[str] = []
    _validate(doc, schema, schema, "$", errs)
    return errs


# --- Konsistenz / referenzielle Integrität -------------------------------------
_STATE_RULES = {
    "complete": lambda s: s["positions_incomplete"] == 0 and s["positions_unchecked"] == 0,
    "incomplete": lambda s: s["positions_incomplete"] > 0 and s["positions_unchecked"] == 0,
    "cancelled": lambda s: s["positions_unchecked"] > 0,
    "failed": lambda s: True,
}


def consistency_problems(doc: dict) -> list[str]:
    p: list[str] = []
    st, pos = doc["status"], doc["positions"]
    n = st["positions_planned"]
    # Zähler
    if st["positions_complete"] + st["positions_incomplete"] + st["positions_unchecked"] != n:
        p.append("Zähler: vollständig + unvollständig + ungeprüft ≠ geplant")
    if len(pos) != n:
        p.append(f"Zähler: {len(pos)} Stellungseinträge ≠ {n} geplant")
    by = {"complete": 0, "incomplete": 0, "unchecked": 0}
    for e in pos:
        by[e["status"]] += 1
    for k, f in (("complete", "positions_complete"), ("incomplete", "positions_incomplete"),
                 ("unchecked", "positions_unchecked")):
        if by[k] != st[f]:
            p.append(f"Zähler: {by[k]} Stellungen »{k}« ≠ status.{f} = {st[f]}")
    cache = sum(1 for e in pos if e["from_cache"])
    if cache != st["cache_hits"]:
        p.append(f"Zähler: {cache} Stellungen aus dem Cache ≠ status.cache_hits = {st['cache_hits']}")
    if any(e["from_cache"] and e["status"] != "complete" for e in pos):
        p.append("Zähler: Cache-Treffer bei nicht vollständiger Stellung")
    occ = sum(len(e["occurrences"]) for e in pos)
    if occ != st["occurrences"]:
        p.append(f"Zähler: {occ} Fundstellen ≠ status.occurrences = {st['occurrences']}")
    rule = _STATE_RULES.get(st["state"])
    if rule is not None and not rule(st):
        p.append(f"Zustand »{st['state']}« passt nicht zu den Zählern")
    if st["is_complete"] != (st["state"] == "complete"):
        p.append("is_complete widerspricht state")
    # Eindeutigkeit + Integrität
    keys = [e["position_key"] for e in pos]
    if len(set(keys)) != len(keys):
        p.append("Stellungskennungen nicht eindeutig")
    index = {e["position_key"]: e for e in pos}
    chapters = set(doc["metadata"]["chapters"])
    for e in pos:
        for o in e["occurrences"]:
            if chapters and o["chapter"] not in chapters:
                p.append(f"Fundstelle in unbekanntem Kapitel »{o['chapter']}«")
        if e.get("history_hash") and len(e["history_hash"]) == 64 and doc["metadata"]["analysis_mode"] == "history":
            if not e["position_key"].endswith("hist:" + e["history_hash"][:16]):
                p.append(f"history_hash passt nicht zur Stellungskennung {e['position_key']}")
    expected = {"own": {}, "opp": set(), "end": {}}
    for e in pos:
        if e["status"] == "unchecked":
            continue
        for o in e["occurrences"]:
            if o["kind"] == "own":
                expected["own"][(e["position_key"], o["chapter"], o["path"])] = len(o["moves"])
            elif o["kind"] == "end":
                k = (e["position_key"], o["chapter"], o["path"])
                expected["end"][k] = expected["end"].get(k, 0) + 1
            else:
                expected["opp"].add(e["position_key"])
    got_own: dict = {}
    for i, r in enumerate(doc["own_moves"]):
        e = index.get(r["position_key"])
        if e is None:
            p.append(f"own_moves[{i}]: unbekannte Stellungskennung")
            continue
        if e["status"] == "unchecked":
            p.append(f"own_moves[{i}]: Ergebnis zu ungeprüfter Stellung")
        if r["fen"] != e["fen"]:
            p.append(f"own_moves[{i}]: FEN weicht vom Stellungseintrag ab")
        if r["occurrences"] != e["occurrences"]:
            p.append(f"own_moves[{i}]: Fundstellen weichen ab")
        if e["status"] == "complete" and not r["complete"]:
            p.append(f"own_moves[{i}]: unvollständig, Stellung aber »complete«")
        k = (r["position_key"], r["chapter"], r["path"])
        got_own[k] = got_own.get(k, 0) + 1
    if got_own != expected["own"]:
        p.append("own_moves: Zeilen passen nicht zu den eigenen Fundstellen der geprüften Stellungen")
    got_opp = [r["position_key"] for r in doc["opponent_positions"]]
    if len(set(got_opp)) != len(got_opp):
        p.append("opponent_positions: Stellung doppelt")
    if set(got_opp) != expected["opp"]:
        p.append("opponent_positions: passen nicht zu den Gegnerfundstellen der geprüften Stellungen")
    for i, r in enumerate(doc["opponent_positions"]):
        e = index.get(r["position_key"])
        if e is None:
            p.append(f"opponent_positions[{i}]: unbekannte Stellungskennung")
        elif e["status"] == "complete" and not r["complete"]:
            p.append(f"opponent_positions[{i}]: unvollständig, Stellung aber »complete«")
    got_end: dict = {}
    for i, r in enumerate(doc["endpoints"]):
        e = index.get(r["position_key"])
        if e is None:
            p.append(f"endpoints[{i}]: unbekannte Stellungskennung")
            continue
        k = (r["position_key"], r["chapter"], r["path"])
        got_end[k] = got_end.get(k, 0) + 1
    if got_end != expected["end"]:
        p.append("endpoints: Zeilen passen nicht zu den Variantenenden der geprüften Stellungen")
    for i, r in enumerate(doc["reference_analyses"]):
        if r["position_key"] not in index:
            p.append(f"reference_analyses[{i}]: unbekannte Stellungskennung")
    # Kapitelzusammenfassung gegen Stellungsliste
    for c in doc["chapter_summary"]:
        keys_c = {e["position_key"] for e in pos if any(o["chapter"] == c["chapter"] for o in e["occurrences"])}
        occ_c = sum(1 for e in pos for o in e["occurrences"] if o["chapter"] == c["chapter"])
        comp_c = sum(1 for k in keys_c if index[k]["status"] == "complete")
        if (c["positions_unique"], c["occurrences"], c["positions_complete"]) != (len(keys_c), occ_c, comp_c):
            p.append(f"chapter_summary »{c['chapter']}«: Zahlen passen nicht zur Stellungsliste")
    return p


def check_export(doc: dict) -> list[str]:
    errs = validate_schema(doc)
    if errs:                               # Konsistenz setzt die Struktur voraus
        return errs
    return consistency_problems(doc)
