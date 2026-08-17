"""Deterministic natural-key -> HydraDB node id.

HydraDB node ids must be non-negative integers (`plan/context/hydradb-capabilities.md`
§2), so every natural key needs a number. A hash is the obvious shortcut and it is the
wrong one: hash collisions are silent (two artifacts quietly become one node) and a
truncated hash is not reproducible. Instead we sort the keys of a label and count.
Sorting is what makes a re-run byte-identical; counting is what makes collisions
impossible.

Each label owns a numeric block, so `id // 1_000_000` names the type on sight — which
matters because HydraDB returns bare `vertex_id`s from paths and there is no
`RETURN labels(n)` to ask with (§1.1). The blocks below reproduce the ids already live
in `cell-0` for Person, Product and Channel, byte for byte.

Assignment is append-only within a block: keys already in a saved map keep their id, new
keys are appended in sorted order after that block's high-water mark, and keys that
disappear from the corpus are retained rather than recycled. Growing the corpus can
therefore never rewire edges already in the database.
"""
from __future__ import annotations

import json
from pathlib import Path

DEFAULT_PATH = Path("data/id_map.json")

# label -> first id of its block. Gaps are deliberate: Artifact needs room to grow and
# every other label needs room for a corpus ten times this one.
BLOCKS = {
    "Person": 1_000_000,
    "Customer": 2_000_000,
    "Role": 3_000_000,
    "Product": 4_000_000,
    "Release": 5_000_000,
    "Channel": 6_000_000,
    "Artifact": 10_000_000,
}
BLOCK_SIZE = 1_000_000
_ARTIFACT_ROOM = 100_000_000 - BLOCKS["Artifact"]


class IdMap:
    """(label, key) -> int. Built once, then read-only."""

    def __init__(self, labels: dict[str, dict[str, int]]):
        self.labels = labels

    # -- construction ---------------------------------------------------------

    @classmethod
    def build(cls, keys, previous: "IdMap | None" = None) -> "IdMap":
        """Assign an id to every (label, key) in `keys`, honouring `previous`.

        `keys` may contain duplicates and may arrive in any order; everything is
        sorted before assignment, which is the whole point.
        """
        labels: dict[str, dict[str, int]] = (
            {lab: dict(m) for lab, m in previous.labels.items()} if previous else {})

        wanted: dict[str, set[str]] = {}
        for label, key in keys:
            if label not in BLOCKS:
                raise KeyError(f"no id block defined for label {label!r}")
            wanted.setdefault(label, set()).add(key)

        for label, keyset in sorted(wanted.items()):
            taken = labels.setdefault(label, {})
            base = BLOCKS[label]
            nxt = max(taken.values()) + 1 if taken else base
            for key in sorted(keyset - set(taken)):
                taken[key] = nxt
                nxt += 1
            room = _ARTIFACT_ROOM if label == "Artifact" else BLOCK_SIZE
            if nxt - base > room:
                raise OverflowError(
                    f"label {label!r} needs {nxt - base} ids but its block holds {room}")
        return cls(labels)

    # -- access ---------------------------------------------------------------

    def __getitem__(self, ref: tuple[str, str]) -> int:
        label, key = ref
        try:
            return self.labels[label][key]
        except KeyError:
            raise KeyError(f"no id for {label}:{key!r} — id map was built without it") from None

    def __len__(self) -> int:
        return sum(len(m) for m in self.labels.values())

    def count(self, label: str) -> int:
        return len(self.labels.get(label, {}))

    def ids(self) -> list[int]:
        return sorted(i for m in self.labels.values() for i in m.values())

    # -- persistence ----------------------------------------------------------

    def dumps(self) -> str:
        """Canonical serialisation. `sort_keys` is what makes it byte-identical."""
        return json.dumps({"labels": self.labels}, sort_keys=True, separators=(",", ":"))

    def save(self, path: Path | str = DEFAULT_PATH) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.dumps())
        return path

    @classmethod
    def load(cls, path: Path | str = DEFAULT_PATH) -> "IdMap":
        return cls(json.loads(Path(path).read_text())["labels"])

    @classmethod
    def load_if_exists(cls, path: Path | str = DEFAULT_PATH) -> "IdMap | None":
        return cls.load(path) if Path(path).exists() else None
