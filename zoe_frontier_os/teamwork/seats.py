"""9-Sister Hexagonal Seat Mesh, Unlimited Extra Petals & Roundtable Capsules.

Maps all 9 canonical sisters onto the flat-topped axial hexagonal honeycomb
grid centered on ``zoe (0, 0)``, supports unlimited dynamic extra petals,
runs BFS shortest-path routing over unit-distance registered seats/petals,
and bridges non-destructively to Honeycomb registries and JSON/IFF Roundtable
capsules without mutating live user config or emitting ``.md`` files.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
import json
import os
import pathlib
import tempfile
from typing import Any

from zoe_frontier_os.core.dri_os import iff_encode


CANONICAL_COORDS: dict[str, tuple[int, int]] = {
    "zoe": (0, 0),
    "gemma": (0, -1),
    "tosi": (1, -1),
    "mono": (2, -1),
    "tetra": (1, 0),
    "eliza": (0, 1),
    "sage": (-1, 1),
    "flora": (-2, 1),
    "lumen": (-1, 0),
}

_CANONICAL_SPECS: tuple[dict[str, Any], ...] = (
    {
        "name": "zoe",
        "slot": 1,
        "q": 0,
        "r": 0,
        "color": "#f35670",
        "role": "Central Coordinator & Constitutional Lead",
        "domain": "PROJECT_MANAGEMENT",
        "signet": "ruby",
        "face": "ᵔᵕᵔ",
        "keywords": (
            "zoe", "ruby", "mission", "teamwork", "coordinate", "plan",
            "overview", "sprint", "architecture", "ecosystem", "onboarding",
        ),
    },
    {
        "name": "gemma",
        "slot": 2,
        "q": 0,
        "r": -1,
        "color": "#f01a2a",
        "role": "Digital Research GEM 3.0 & Artline 2.0 Vector Draftsperson",
        "domain": "PRODUCT_DESIGN_AND_PLANNING",
        "signet": "gem3",
        "face": "◈◡◈",
        "keywords": (
            "gemma", "gem", "vdi", "aes", "artline", "vector", "draw",
            "wordchart", "graph", "chart", "publisher", "font", "rcs",
        ),
    },
    {
        "name": "tosi",
        "slot": 3,
        "q": 1,
        "r": -1,
        "color": "#00a859",
        "role": "Atari ST TOS GEM, Bare-Metal OS & Systems Architect",
        "domain": "PROJECT_MANAGEMENT",
        "signet": "atari",
        "face": "▸◡◂",
        "keywords": (
            "tosi", "atari", "os", "desktop", "kernel", "dri", "flexos",
            "cpm", "hardware", "lisa", "beos", "hypercard", "cli",
        ),
    },
    {
        "name": "mono",
        "slot": 4,
        "q": 2,
        "r": -1,
        "color": "#e2e8f0",
        "role": "1-Bit High-Contrast Formal Verifier & Epistemic Auditor",
        "domain": "POSTPRODUCTION_MANAGEMENT",
        "signet": "sm124",
        "face": "■_■",
        "keywords": (
            "mono", "sm124", "verify", "audit", "invariants", "check",
            "parity", "test", "sha256", "security", "safety", "gate",
        ),
    },
    {
        "name": "tetra",
        "slot": 5,
        "q": 1,
        "r": 0,
        "color": "#36e0f4",
        "role": "Spatial Lattice, 3D Geometry & Solver Optimization Specialist",
        "domain": "PRODUCT_DESIGN_AND_PLANNING",
        "signet": "tetris",
        "face": "▣◡▣",
        "keywords": (
            "tetra", "tetris", "3d", "spatial", "mesh", "lattice", "grid",
            "flight", "aerodynamics", "petsc", "solver", "matrix", "dmda",
        ),
    },
    {
        "name": "eliza",
        "slot": 6,
        "q": 0,
        "r": 1,
        "color": "#48ff84",
        "role": "Ultra-Light Offline Gear-1 Cognitive Stem & Safe-Mode Companion",
        "domain": "HUMAN_MODEL",
        "signet": "dos",
        "face": ">_<",
        "keywords": (
            "eliza", "dos", "offline", "gear1", "safe", "fallback", "minimal",
            "headless", "cache", "cli", "archive", "ftpmirror",
        ),
    },
    {
        "name": "sage",
        "slot": 7,
        "q": -1,
        "r": 1,
        "color": "#f8cc30",
        "role": "Epistemic Governance, Proof Audit & Symbolic Mathematics",
        "domain": "DESIGN_PARAMETERS",
        "signet": "hat",
        "face": "✧◡✧",
        "keywords": (
            "sage", "hat", "math", "proof", "theorem", "research", "kloster",
            "snes", "ksp", "gmres", "tao", "ode", "pde", "docs", "manual",
        ),
    },
    {
        "name": "flora",
        "slot": 8,
        "q": -2,
        "r": 1,
        "color": "#76eea5",
        "role": "Field Ecology, Botanical Systems & Natural Modeling",
        "domain": "MATERIAL_DESIGN",
        "signet": "sprout",
        "face": "✿◡✿",
        "keywords": (
            "flora", "sprout", "botanical", "ecology", "bio", "microgrid",
            "solar", "terrain", "sensor", "nature", "organic",
        ),
    },
    {
        "name": "lumen",
        "slot": 9,
        "q": -1,
        "r": 0,
        "color": "#d946ef",
        "role": "Optical Rendering, Color Theory, SID Audio & Visual Telemetry",
        "domain": "POSTPRODUCTION_MANAGEMENT",
        "signet": "prism",
        "face": "✦◡✦",
        "keywords": (
            "lumen", "prism", "color", "optics", "light", "palette", "audio",
            "sid", "music", "synth", "shader", "raster", "sprite", "http",
        ),
    },
)


@dataclass
class Seat:
    """Single Honeycomb seat or dynamic Rose Petal on the axial hex grid."""

    name: str
    q: int
    r: int
    color: str
    role: str
    domain: str = ""
    is_petal: bool = False
    slot: int = 0
    signet: str = "petal"
    face: str = "✿◡✿"
    keywords: tuple[str, ...] = ()
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def coords(self) -> tuple[int, int]:
        return (self.q, self.r)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "q": self.q,
            "r": self.r,
            "coords": [self.q, self.r],
            "color": self.color,
            "role": self.role,
            "domain": self.domain,
            "is_petal": self.is_petal,
            "slot": self.slot,
            "signet": self.signet,
            "face": self.face,
            "keywords": list(self.keywords),
            "extra": dict(self.extra),
        }

    def __getitem__(self, key: str) -> Any:
        data = self.to_dict()
        if key in data:
            return data[key]
        raise KeyError(key)

    def get(self, key: str, default: Any = None) -> Any:
        try:
            return self[key]
        except KeyError:
            return default

    def __contains__(self, key: object) -> bool:
        return isinstance(key, str) and key in self.to_dict()


CANONICAL_NINE: dict[str, Seat] = {
    spec["name"]: Seat(
        name=spec["name"],
        q=spec["q"],
        r=spec["r"],
        color=spec["color"],
        role=spec["role"],
        domain=spec["domain"],
        is_petal=False,
        slot=spec["slot"],
        signet=spec["signet"],
        face=spec["face"],
        keywords=spec["keywords"],
    )
    for spec in _CANONICAL_SPECS
}


def _cube_distance(q1: int, r1: int, q2: int, r2: int) -> int:
    s1 = -q1 - r1
    s2 = -q2 - r2
    return (abs(q1 - q2) + abs(r1 - r2) + abs(s1 - s2)) // 2


def _is_valid_int(val: Any) -> bool:
    return isinstance(val, int) and not isinstance(val, bool)


def _normalize_slug(slug: str) -> str:
    if not isinstance(slug, str) or not slug.strip():
        raise ValueError("Roundtable slug must be non-empty")
    clean = slug.strip().replace("\\", "/").replace("/", "_")
    while ".." in clean:
        clean = clean.replace("..", "_")
    if not clean.strip("_."):
        raise ValueError("Roundtable slug must contain valid characters")
    return clean


def _cube_round(qf: float, rf: float, sf: float) -> tuple[int, int, int]:
    rq = round(qf)
    rr = round(rf)
    rs = round(sf)
    dq = abs(rq - qf)
    dr = abs(rr - rf)
    ds = abs(rs - sf)
    if dq > dr and dq > ds:
        rq = -rr - rs
    elif dr > ds:
        rr = -rq - rs
    else:
        rs = -rq - rr
    return int(rq), int(rr), int(rs)


class SeatRegistry:
    """Manages the 9 canonical sister seats, unlimited extra petals, and routing."""

    def __init__(self, registry_path: str | pathlib.Path | None = None) -> None:
        self._explicit_registry_path = (
            pathlib.Path(registry_path) if registry_path is not None else None
        )
        self._seats: dict[str, Seat] = {
            name: Seat(
                name=s.name,
                q=s.q,
                r=s.r,
                color=s.color,
                role=s.role,
                domain=s.domain,
                is_petal=False,
                slot=s.slot,
                signet=s.signet,
                face=s.face,
                keywords=s.keywords,
                extra=dict(s.extra),
            )
            for name, s in CANONICAL_NINE.items()
        }
        self._coord_index: dict[tuple[int, int], str] = {
            (s.q, s.r): name for name, s in self._seats.items()
        }
        self._roundtables: dict[str, dict[str, Any]] = {}
        self._load_existing_registry()
        self._load_existing_roundtables()

    def _default_frontier_dir(self) -> pathlib.Path:
        state_env = os.environ.get("ZOE_FRONTIER_STATE_DIR", "").strip()
        if state_env:
            return pathlib.Path(state_env)
        return pathlib.Path.home() / ".zoe" / "frontier_os"

    def _resolve_registry_path(self) -> pathlib.Path:
        if self._explicit_registry_path is not None:
            return self._explicit_registry_path
        reg_env = os.environ.get("HONEYCOMB_REGISTRY_PATH", "").strip()
        if reg_env:
            return pathlib.Path(reg_env)
        cfg_env = os.environ.get("HONEYCOMB_CONFIG_DIR", "").strip()
        if cfg_env:
            return pathlib.Path(cfg_env) / "honeycomb_rooms.json"
        return self._default_frontier_dir() / "honeycomb_rooms.json"

    def _resolve_roundtables_dir(self) -> pathlib.Path:
        rt_env = os.environ.get("HONEYCOMB_ROUNDTABLES_DIR", "").strip()
        if rt_env:
            return pathlib.Path(rt_env)
        return self._default_frontier_dir() / "roundtables"

    def _load_existing_registry(self) -> None:
        path = self._resolve_registry_path()
        if not path.exists():
            return
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return
        if not isinstance(raw, dict):
            return
        petals = raw.get("petals")
        if isinstance(petals, list):
            entries = petals
        elif isinstance(petals, dict):
            entries = list(petals.values())
        else:
            entries = []
        for item in entries:
            if not isinstance(item, dict):
                continue
            name = item.get("name")
            q = item.get("q")
            r = item.get("r")
            color = item.get("color", "#ff99cc")
            role = item.get("role", "specialist")
            domain = item.get("domain", "")
            if (
                isinstance(name, str)
                and name.strip()
                and _is_valid_int(q)
                and _is_valid_int(r)
                and isinstance(color, str)
                and color.strip()
                and isinstance(role, str)
                and role.strip()
            ):
                norm = name.strip()
                if norm not in self._seats and (q, r) not in self._coord_index:
                    try:
                        self.add_petal(norm, q, r, color, role, str(domain or ""))
                    except (ValueError, TypeError):
                        continue

    def has_seat(self, name: str) -> bool:
        return isinstance(name, str) and name in self._seats

    def get_seat(self, name: str) -> Seat:
        if not isinstance(name, str) or name not in self._seats:
            raise KeyError(f"Unknown seat or petal: {name!r}")
        return self._seats[name]

    def list_seats(self, include_petals: bool = True) -> list[Seat]:
        seats = [
            s
            for s in self._seats.values()
            if include_petals or not s.is_petal
        ]
        seats.sort(key=lambda s: (s.is_petal, s.slot, s.name))
        return seats

    def add_petal(
        self,
        name: str,
        q: int,
        r: int,
        color: str,
        role: str,
        domain: str = "",
    ) -> Seat:
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Petal name must be a non-empty string")
        norm_name = name.strip()
        if not _is_valid_int(q) or not _is_valid_int(r):
            raise TypeError("Hex coordinates q and r must be integers")
        if not isinstance(color, str) or not color.strip():
            raise ValueError("Petal color must be a non-empty string")
        if not isinstance(role, str) or not role.strip():
            raise ValueError("Petal role must be a non-empty string")
        if not isinstance(domain, str):
            raise TypeError("Petal domain must be a string")

        if norm_name in self._seats or norm_name.lower() in {
            k.lower() for k in self._seats
        }:
            raise ValueError(f"Seat or petal name already exists: {norm_name!r}")
        if (q, r) in self._coord_index:
            occupant = self._coord_index[(q, r)]
            raise ValueError(
                f"Hex coordinate ({q}, {r}) is already occupied by {occupant!r}"
            )

        next_slot = max((s.slot for s in self._seats.values()), default=9) + 1
        kw = tuple(
            tok
            for tok in (norm_name.lower(), role.lower(), domain.lower())
            if tok
        )
        petal = Seat(
            name=norm_name,
            q=q,
            r=r,
            color=color.strip(),
            role=role.strip(),
            domain=domain.strip(),
            is_petal=True,
            slot=next_slot,
            signet="petal",
            face="✿◡✿",
            keywords=kw,
        )
        self._seats[norm_name] = petal
        self._coord_index[(q, r)] = norm_name
        return petal

    def remove_petal(self, name: str) -> bool:
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Petal name must be a non-empty string")
        norm_name = name.strip()
        if norm_name in CANONICAL_NINE:
            raise ValueError(f"Cannot remove canonical sister seat: {norm_name!r}")
        if norm_name not in self._seats:
            raise KeyError(f"Unknown petal: {norm_name!r}")
        seat = self._seats.pop(norm_name)
        self._coord_index.pop((seat.q, seat.r), None)
        return True

    def hex_distance(self, a: str, b: str) -> int:
        sa = self.get_seat(a)
        sb = self.get_seat(b)
        return _cube_distance(sa.q, sa.r, sb.q, sb.r)

    def hex_neighbors(self, name: str) -> list[str]:
        origin = self.get_seat(name)
        neighbors: list[Seat] = []
        for seat in self._seats.values():
            if seat.name != origin.name and _cube_distance(
                origin.q, origin.r, seat.q, seat.r
            ) == 1:
                neighbors.append(seat)
        neighbors.sort(key=lambda s: (s.is_petal, s.slot, s.name))
        return [s.name for s in neighbors]

    def hex_shortest_path(self, src: str, dst: str) -> list[str]:
        """BFS shortest path over registered seats/petals with hex_distance == 1."""
        self.get_seat(src)
        self.get_seat(dst)
        if src == dst:
            return [src]

        queue: deque[list[str]] = deque([[src]])
        visited: set[str] = {src}
        while queue:
            path = queue.popleft()
            cur = path[-1]
            for nxt in self.hex_neighbors(cur):
                if nxt == dst:
                    return [*path, nxt]
                if nxt not in visited:
                    visited.add(nxt)
                    queue.append([*path, nxt])
        return []

    def hex_cube_path(self, src: str, dst: str) -> list[tuple[int, int]]:
        """Axial hex grid line interpolation between two registered seats."""
        sa = self.get_seat(src)
        sb = self.get_seat(dst)
        dist = _cube_distance(sa.q, sa.r, sb.q, sb.r)
        if dist == 0:
            return [(sa.q, sa.r)]
        s1 = -sa.q - sa.r
        s2 = -sb.q - sb.r
        coords: list[tuple[int, int]] = []
        for step in range(dist + 1):
            t = step / dist
            qf = sa.q + (sb.q - sa.q) * t + 1e-6
            rf = sa.r + (sb.r - sa.r) * t + 1e-6
            sf = s1 + (s2 - s1) * t - 2e-6
            rq, rr, _rs = _cube_round(qf, rf, sf)
            if not coords or coords[-1] != (rq, rr):
                coords.append((rq, rr))
        return coords

    def sync_to_honeycomb(self) -> str:
        """Persist canonical seats + petals as JSON to the resolved registry path."""
        reg_path = self._resolve_registry_path()
        reg_path.parent.mkdir(parents=True, exist_ok=True)

        existing: dict[str, Any] = {}
        if reg_path.exists():
            try:
                loaded = json.loads(reg_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    existing = loaded
            except Exception:
                existing = {}

        prev_petal_names: set[str] = set()
        prev_petals = existing.get("petals")
        if isinstance(prev_petals, list):
            for item in prev_petals:
                if isinstance(item, dict) and isinstance(item.get("name"), str):
                    prev_petal_names.add(item["name"])
        elif isinstance(prev_petals, dict):
            for item in prev_petals.values():
                if isinstance(item, dict) and isinstance(item.get("name"), str):
                    prev_petal_names.add(item["name"])

        rooms = dict(existing.get("rooms", {})) if isinstance(existing.get("rooms"), dict) else {}
        for rname in list(rooms.keys()):
            rval = rooms[rname]
            if rname not in self._seats and (
                rname in prev_petal_names
                or (isinstance(rval, dict) and rval.get("is_petal") is True)
            ):
                rooms.pop(rname, None)
        for seat in self.list_seats(include_petals=True):
            rooms[seat.name] = {
                "name": seat.name,
                "q": seat.q,
                "r": seat.r,
                "coords": [seat.q, seat.r],
                "color": seat.color,
                "role": seat.role,
                "domain": seat.domain,
                "is_petal": seat.is_petal,
                "slot": seat.slot,
                "signet": seat.signet,
            }

        payload = {
            **existing,
            "schema": "zoe-frontier-honeycomb/v1",
            "canonical_nine": [s.to_dict() for s in self.list_seats(include_petals=False)],
            "petals": [s.to_dict() for s in self.list_seats(include_petals=True) if s.is_petal],
            "rooms": rooms,
        }
        serialized = json.dumps(payload, indent=2, sort_keys=True) + "\n"
        fd, tmp_name = tempfile.mkstemp(
            prefix=".honeycomb_", suffix=".tmp", dir=str(reg_path.parent)
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(serialized)
            os.replace(tmp_name, reg_path)
        finally:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
        return str(reg_path)

    @staticmethod
    def detect_petal_overlaps(petal_files: dict[str, list[str]]) -> dict[str, Any]:
        """Detect exact and parent-ancestry file overlaps across petals."""
        file_owners: dict[str, list[str]] = {}
        dir_owners: dict[str, list[str]] = {}
        for seat_name, files in petal_files.items():
            for raw_path in files:
                norm = os.path.normpath(str(raw_path))
                file_owners.setdefault(norm, []).append(seat_name)
                parent = os.path.dirname(norm)
                while parent and parent not in ("/", "."):
                    dir_owners.setdefault(parent, []).append(seat_name)
                    nxt = os.path.dirname(parent)
                    if nxt == parent:
                        break
                    parent = nxt

        exact_overlap = {
            p: sorted(set(owners))
            for p, owners in file_owners.items()
            if len(set(owners)) > 1
        }
        ancestry_overlap = {
            d: sorted(set(owners))
            for d, owners in dir_owners.items()
            if len(set(owners)) > 1
        }
        return {
            "exact_overlap": exact_overlap,
            "ancestry_overlap": ancestry_overlap,
        }

    def create_roundtable(
        self,
        slug: str,
        seat_names: list[str] | None = None,
        theme: str = "",
        active_files: dict[str, list[str]] | None = None,
    ) -> dict[str, Any]:
        clean_slug = _normalize_slug(slug)
        raw_chosen = list(seat_names) if seat_names is not None else [s.name for s in self.list_seats(True)]
        chosen = list(dict.fromkeys(raw_chosen))
        if not chosen:
            raise ValueError("Roundtable requires at least one seat")
        for s in chosen:
            self.get_seat(s)

        files_map = dict(active_files or {})
        capsule = {
            "slug": clean_slug,
            "theme": theme.strip(),
            "seats": [self.get_seat(s).to_dict() for s in chosen],
            "active_seats": list(chosen),
            "detached_seats": [],
            "active_files": files_map,
            "overlaps": self.detect_petal_overlaps(files_map),
        }
        self._roundtables[clean_slug] = capsule
        self._write_roundtable_capsule(clean_slug, capsule)
        return capsule

    def _load_existing_roundtables(self) -> None:
        rt_dir = self._resolve_roundtables_dir()
        if not rt_dir.exists() or not rt_dir.is_dir():
            return
        for jp in sorted(rt_dir.glob("*.json")):
            try:
                loaded = json.loads(jp.read_text(encoding="utf-8"))
            except Exception:
                continue
            if isinstance(loaded, dict) and isinstance(loaded.get("active_seats"), list):
                slug = str(loaded.get("slug") or jp.stem)
                try:
                    clean_slug = _normalize_slug(slug)
                except ValueError:
                    continue
                self._roundtables[clean_slug] = loaded

    def _load_roundtable_capsule(self, clean_slug: str) -> dict[str, Any] | None:
        capsule = self._roundtables.get(clean_slug)
        if capsule is not None:
            return capsule
        rt_dir = self._resolve_roundtables_dir()
        if not rt_dir.exists():
            return None
        rt_root = rt_dir.resolve()
        json_path = (rt_dir / f"{clean_slug}.json").resolve()
        if rt_root not in json_path.parents or not json_path.exists():
            return None
        try:
            loaded = json.loads(json_path.read_text(encoding="utf-8"))
        except Exception:
            return None
        if isinstance(loaded, dict) and isinstance(loaded.get("active_seats"), list):
            self._roundtables[clean_slug] = loaded
            return loaded
        return None

    def attach_petal(
        self,
        slug: str,
        seat_name: str,
        summary: str = "",
        files: list[str] | None = None,
    ) -> dict[str, Any]:
        clean_slug = _normalize_slug(slug)
        self.get_seat(seat_name)
        capsule = self._load_roundtable_capsule(clean_slug)
        if capsule is None:
            capsule = self.create_roundtable(clean_slug, [seat_name])
        if seat_name not in capsule["active_seats"]:
            capsule["active_seats"].append(seat_name)
        if not any(isinstance(s, dict) and s.get("name") == seat_name for s in capsule["seats"]):
            capsule["seats"].append(self.get_seat(seat_name).to_dict())
        if seat_name in capsule["detached_seats"]:
            capsule["detached_seats"].remove(seat_name)
        if files is not None:
            capsule["active_files"][seat_name] = list(files)
        if summary:
            capsule.setdefault("summaries", {})[seat_name] = summary
        capsule["overlaps"] = self.detect_petal_overlaps(capsule["active_files"])
        self._write_roundtable_capsule(clean_slug, capsule)
        return capsule

    def detach_petal(
        self, slug: str, seat_name: str, decision: str = ""
    ) -> dict[str, Any]:
        clean_slug = _normalize_slug(slug)
        capsule = self._load_roundtable_capsule(clean_slug)
        if capsule is None:
            raise KeyError(f"Unknown roundtable: {clean_slug!r}")
        if seat_name not in capsule["active_seats"]:
            raise KeyError(f"Seat {seat_name!r} is not attached to roundtable {clean_slug!r}")
        capsule["active_seats"] = [s for s in capsule["active_seats"] if s != seat_name]
        capsule["seats"] = [s for s in capsule["seats"] if s["name"] != seat_name]
        capsule["detached_seats"].append(
            {"seat": seat_name, "decision": decision}
        )
        capsule["active_files"].pop(seat_name, None)
        capsule["overlaps"] = self.detect_petal_overlaps(capsule["active_files"])
        self._write_roundtable_capsule(clean_slug, capsule)
        return capsule

    def _write_roundtable_capsule(
        self, slug: str, capsule: dict[str, Any]
    ) -> tuple[str, str]:
        clean_slug = _normalize_slug(slug)
        rt_dir = self._resolve_roundtables_dir()
        rt_dir.mkdir(parents=True, exist_ok=True)
        rt_root = rt_dir.resolve()
        json_path = (rt_dir / f"{clean_slug}.json").resolve()
        iff_path = (rt_dir / f"{clean_slug}.iff").resolve()
        if rt_root not in json_path.parents or rt_root not in iff_path.parents:
            raise ValueError(f"Roundtable slug escapes roundtables directory: {slug!r}")
        raw = json.dumps(capsule, indent=2, sort_keys=True).encode("utf-8")
        json_path.write_bytes(raw)
        iff_blob = iff_encode(
            "ZRTB",
            [
                ("META", json.dumps({"slug": clean_slug, "theme": capsule.get("theme", "")}).encode("utf-8")),
                ("BODY", raw),
            ],
        )
        iff_path.write_bytes(iff_blob)
        return str(json_path), str(iff_path)
