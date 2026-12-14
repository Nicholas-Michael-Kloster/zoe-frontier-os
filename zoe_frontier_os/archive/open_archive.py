"""Offline-safe Open-Archive Explorer & Software-Lineage Studio (Feature F22).

Conceptual model of https://ftpmirror.your.org/pub/ with zero network imports,
zero bulk downloads, POSIX ls-lR & FreeBSD 13-field INDEX parsers/generators,
XSS-safe HEADER.html/README renderer, SHA256SUMS hashlib verifier, interactive
acyclic Software-Lineage DAG, and VDI/Graph/DRI integration.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
import hashlib
import html
import re
from typing import Any, Sequence

from zoe_frontier_os import EPISTEMIC_INVARIANTS
from zoe_frontier_os.core.dri_os import DRIEnvironment
from zoe_frontier_os.core.fontware import FontManager
from zoe_frontier_os.core.vdi import (
    ALI_CENTER,
    ALI_LEFT,
    ALI_TOP,
    FIS_SOLID,
    LE_ARROWED,
    LE_SQUARED,
    LT_SOLID,
    MD_REPLACE,
    VDIWorkstation,
)
from zoe_frontier_os.presentation.graph import GraphDocument


CANONICAL_PUB_BRANCHES: tuple[str, ...] = (
    "FreeBSD",
    "FreeBSD-Archive",
    "FreeBSD-CVS",
    "NetBSD",
    "pkgsrc",
    "ubuntu",
    "centos",
    "CentOS-Stream-All",
    "fedora-epel",
    "percona",
    "kiwix",
    "wikimedia",
    "historical",
)

_HEX64_RE = re.compile(r"^[0-9a-fA-F]{64}$")
_BSD_SHA256_RE = re.compile(r"^SHA256\s+\((.+)\)\s*=\s*([0-9a-fA-F]+)\s*$")
_GNU_SHA256_RE = re.compile(r"^([0-9a-fA-F]+)\s+[\* ]?(.+)$")
_LS_MODE_RE = re.compile(r"^[-dlcbps][-rwxstST]{9}[+@.]?$")


@dataclass
class ArchiveEntry:
    """Metadata entry inside the conceptual /pub/ open-archive catalog."""

    name: str
    path: str
    kind: str = "file"  # "dir" | "file" | "symlink"
    size: int = 0
    permissions: str = "-rw-r--r--"
    owner: str = "archive"
    group: str = "archive"
    date: str = "Nov 27 12:00"
    target: str = ""
    summary: str = ""
    sha256: str = ""

    def __str__(self) -> str:
        if self.kind == "symlink" and self.target:
            return f"{self.permissions} {self.name} -> {self.target} ({self.path})"
        return f"{self.permissions} {self.name} ({self.path})"

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "path": self.path,
            "kind": self.kind,
            "size": self.size,
            "permissions": self.permissions,
            "owner": self.owner,
            "group": self.group,
            "date": self.date,
            "target": self.target,
            "summary": self.summary,
            "sha256": self.sha256,
        }


@dataclass
class LineageNode:
    """Node in the Software-Lineage Directed Acyclic Graph."""

    node_id: str
    title: str
    year: int
    era: str
    family: str
    parents: list[str] = field(default_factory=list)
    summary: str = ""
    innovations: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "node_id": self.node_id,
            "title": self.title,
            "year": self.year,
            "era": self.era,
            "family": self.family,
            "parents": list(self.parents),
            "summary": self.summary,
            "innovations": list(self.innovations),
        }


# ---------------------------------------------------------------------------
# Pure Functions: ls-lR, INDEX, HEADER.html, SHA256SUMS
# ---------------------------------------------------------------------------

def render_header_html(
    title: str,
    notice: str = "",
    readme_text: str = "",
    mirror_url: str = "https://ftpmirror.your.org/pub/",
) -> str:
    """Render an XSS-safe Apache-style HEADER.html + README preamble."""
    esc_title = html.escape(str(title), quote=True)
    esc_notice = html.escape(str(notice), quote=True)
    esc_readme = html.escape(str(readme_text), quote=True)
    esc_url = html.escape(str(mirror_url), quote=True)
    parts = [
        "<div class=\"open-archive-header\">",
        f"  <h2>{esc_title}</h2>",
        f"  <p class=\"mirror-source\">Conceptual Mirror: <code>{esc_url}</code> (offline, network_calls=0)</p>",
    ]
    if esc_notice:
        parts.append(f"  <p class=\"mirror-notice\">{esc_notice}</p>")
    if esc_readme:
        parts.append(f"  <pre class=\"mirror-readme\">{esc_readme}</pre>")
    parts.append("</div>")
    return "\n".join(parts)


def parse_ls_lr(text: str) -> dict[str, Any]:
    """Parse POSIX ls -lR recursive directory listing text cleanly and resiliently."""
    if not text or not text.strip():
        return {
            "entries": [],
            "directories": [],
            "malformed_lines": [],
            "warnings": [],
            "stats": {"entry_count": 0, "total_bytes": 0},
        }

    entries: list[dict[str, Any]] = []
    directories: list[str] = []
    malformed_lines: list[str] = []
    warnings: list[str] = []
    current_dir = "/"
    total_bytes = 0

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.endswith(":") and not _LS_MODE_RE.match(line.split()[0]):
            current_dir = line[:-1].rstrip("/") or "/"
            if current_dir not in directories:
                directories.append(current_dir)
            continue
        if line.startswith("total "):
            rest = line[6:].strip()
            if rest.isdigit():
                continue
        parts = line.split()
        if len(parts) < 8 or not _LS_MODE_RE.match(parts[0]):
            malformed_lines.append(line)
            warnings.append(f"Skipped malformed ls-lR line: {line[:80]}")
            continue

        mode = parts[0]
        try:
            links = int(parts[1])
            owner = parts[2]
            group = parts[3]
            size = int(parts[4])
        except ValueError:
            malformed_lines.append(line)
            warnings.append(f"Skipped unparseable ls-lR metadata: {line[:80]}")
            continue

        # Detect ISO timestamp (YYYY-MM-DD HH:MM) vs classic 3-token (Mon DD HH:MM|YYYY)
        if re.match(r"^\d{4}-\d{2}-\d{2}$", parts[5]) and len(parts) >= 8:
            date_str = f"{parts[5]} {parts[6]}"
            name_tokens = parts[7:]
        elif len(parts) >= 9:
            date_str = f"{parts[5]} {parts[6]} {parts[7]}"
            name_tokens = parts[8:]
        else:
            malformed_lines.append(line)
            warnings.append(f"Skipped short ls-lR line: {line[:80]}")
            continue

        name_raw = " ".join(name_tokens)
        target = ""
        if mode.startswith("l") and " -> " in name_raw:
            name, target = name_raw.split(" -> ", 1)
            kind = "symlink"
        elif mode.startswith("d"):
            name = name_raw
            kind = "dir"
        else:
            name = name_raw
            kind = "file"

        prefix = "" if current_dir == "/" else current_dir
        full_path = f"{prefix}/{name}".replace("//", "/")
        total_bytes += max(0, size)
        entries.append(
            {
                "directory": current_dir,
                "name": name,
                "path": full_path,
                "kind": kind,
                "permissions": mode,
                "links": links,
                "owner": owner,
                "group": group,
                "size": size,
                "date": date_str,
                "target": target,
            }
        )

    return {
        "entries": entries,
        "directories": directories,
        "malformed_lines": malformed_lines,
        "warnings": warnings,
        "stats": {"entry_count": len(entries), "total_bytes": total_bytes},
    }


def generate_ls_lr(dir_map: dict[str, Sequence[ArchiveEntry]]) -> str:
    """Generate canonical POSIX ls -lR text from a mapping of directory -> entries."""
    lines: list[str] = []
    for directory in sorted(dir_map):
        items = list(dir_map[directory])
        lines.append(f"{directory}:")
        total_blocks = sum(max(1, (e.size + 511) // 512) for e in items)
        lines.append(f"total {total_blocks}")
        for e in items:
            links = 2 if e.kind == "dir" else 1
            name_part = f"{e.name} -> {e.target}" if e.kind == "symlink" and e.target else e.name
            lines.append(
                f"{e.permissions} {links} {e.owner} {e.group} {e.size} {e.date} {name_part}"
            )
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


INDEX_FIELDS: tuple[str, ...] = (
    "pkgname",
    "portpath",
    "prefix",
    "comment",
    "descr",
    "maintainer",
    "categories",
    "extract_depends",
    "patch_depends",
    "fetch_depends",
    "build_depends",
    "run_depends",
    "www",
)


def parse_index(text: str) -> dict[str, Any]:
    """Parse 13-field pipe-delimited FreeBSD Ports / pkgsrc INDEX records."""
    records: list[dict[str, str]] = []
    malformed_lines: list[str] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        parts = line.split("|")
        if len(parts) != 13:
            malformed_lines.append(line)
            continue
        records.append({k: v for k, v in zip(INDEX_FIELDS, parts)})
    return {"records": records, "malformed_lines": malformed_lines}


def generate_index(records: Sequence[dict[str, str]]) -> str:
    """Generate 13-field pipe-delimited FreeBSD INDEX text."""
    lines: list[str] = []
    for rec in records:
        row = [str(rec.get(field_name, "")).replace("|", "/") for field_name in INDEX_FIELDS]
        lines.append("|".join(row))
    return ("\n".join(lines) + "\n") if lines else ""


def generate_sha256sums(files: dict[str, bytes]) -> str:
    """Generate canonical GNU SHA256SUMS manifest text from in-memory bytes."""
    lines: list[str] = []
    for name in sorted(files):
        digest = hashlib.sha256(files[name]).hexdigest()
        lines.append(f"{digest}  {name}")
    return ("\n".join(lines) + "\n") if lines else ""


def verify_sha256sums(manifest: str, files: dict[str, bytes]) -> dict[str, Any]:
    """Verify GNU or BSD SHA256SUMS manifest against a mapping of filename -> bytes.

    Never aborts on first error and never crashes on short/malformed lines.
    """
    verified: list[str] = []
    corrupt: list[str] = []
    missing: list[str] = []
    malformed: list[str] = []
    results: dict[str, str] = {}
    seen_manifest_names: set[str] = set()

    for raw in manifest.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        bsd_m = _BSD_SHA256_RE.match(line)
        if bsd_m:
            fname, digest = bsd_m.group(1).strip(), bsd_m.group(2).lower()
        else:
            gnu_m = _GNU_SHA256_RE.match(line)
            if not gnu_m:
                malformed.append(line)
                continue
            digest, fname = gnu_m.group(1).lower(), gnu_m.group(2).strip()
            if fname.startswith("*"):
                fname = fname[1:]

        if not _HEX64_RE.match(digest) or not fname:
            malformed.append(line)
            if fname:
                seen_manifest_names.add(fname)
                if results.get(fname) != "corrupt":
                    results[fname] = "malformed"
            continue

        seen_manifest_names.add(fname)
        if fname not in files:
            if fname not in missing:
                missing.append(fname)
            results.setdefault(fname, "missing")
            continue

        actual = hashlib.sha256(files[fname]).hexdigest().lower()
        if actual == digest:
            if results.get(fname) not in ("corrupt", "malformed"):
                if fname not in verified:
                    verified.append(fname)
                results[fname] = "verified"
        else:
            if fname in verified:
                verified.remove(fname)
            if fname not in corrupt:
                corrupt.append(fname)
            results[fname] = "corrupt"

    extra = sorted(name for name in files if name not in seen_manifest_names)
    for name in extra:
        results[name] = "extra"

    ok = not corrupt and not missing and not malformed and not extra
    return {
        "verified": verified,
        "corrupt": corrupt,
        "missing": missing,
        "extra": extra,
        "malformed": malformed,
        "results": results,
        "ok": ok,
    }


# ---------------------------------------------------------------------------
# ArchiveCatalog & OpenArchiveStudio
# ---------------------------------------------------------------------------

def _build_default_catalog_tree() -> tuple[dict[str, list[ArchiveEntry]], dict[str, str]]:
    """Construct the offline conceptual /pub/ tree inspired by ftpmirror.your.org/pub/."""
    dirs: dict[str, list[ArchiveEntry]] = {}
    docs: dict[str, str] = {}

    branch_meta: dict[str, tuple[str, list[tuple[str, str, int]]]] = {
        "FreeBSD": (
            "FreeBSD OS releases, packages, and ports INDEX metadata.",
            [("releases", "dir", 4096), ("INDEX-14", "file", 2048), ("README", "file", 512), ("SHA256SUMS", "file", 256)],
        ),
        "FreeBSD-Archive": (
            "Historical FreeBSD releases archived for long-term reproducibility.",
            [("old-releases", "dir", 4096), ("README", "file", 384)],
        ),
        "FreeBSD-CVS": (
            "Legacy FreeBSD CVS repository snapshots and commit lineage.",
            [("src", "dir", 4096), ("README", "file", 320)],
        ),
        "NetBSD": (
            "Portable NetBSD operating system releases across classic architectures.",
            [("NetBSD-10.0", "dir", 4096), ("INDEX", "file", 1024), ("README", "file", 420)],
        ),
        "pkgsrc": (
            "Cross-platform NetBSD pkgsrc portable package build tree.",
            [("current", "dir", 4096), ("INDEX", "file", 1536), ("README", "file", 480)],
        ),
        "ubuntu": (
            "Ubuntu Linux APT pool, dists, and release checksums.",
            [("dists", "dir", 4096), ("pool", "dir", 4096), ("SHA256SUMS", "file", 512)],
        ),
        "centos": (
            "Legacy CentOS Linux distribution vault metadata.",
            [("README", "file", 350), ("HEADER.html", "file", 512)],
        ),
        "CentOS-Stream-All": (
            "CentOS Stream rolling enterprise distribution trees.",
            [("9-stream", "dir", 4096), ("README", "file", 400)],
        ),
        "fedora-epel": (
            "Extra Packages for Enterprise Linux (EPEL) metadata.",
            [("9", "dir", 4096), ("README", "file", 360)],
        ),
        "percona": (
            "Open-source database tools & release manifests.",
            [("apt", "dir", 4096), ("README", "file", 320)],
        ),
        "kiwix": (
            "Offline Wikipedia & educational ZIM archive catalog.",
            [("zim", "dir", 4096), ("library.xml", "file", 1024), ("README", "file", 450)],
        ),
        "wikimedia": (
            "Wikimedia public data dump directory taxonomy.",
            [("enwiki", "dir", 4096), ("backup-index.html", "file", 768), ("README", "file", 420)],
        ),
        "historical": (
            "Digital Research & PC-era software preservation catalog.",
            [("dri", "dir", 4096), ("README", "file", 512)],
        ),
    }

    pub_entries: list[ArchiveEntry] = []
    for branch in CANONICAL_PUB_BRANCHES:
        summary, children = branch_meta[branch]
        bpath = f"/pub/{branch}"
        pub_entries.append(
            ArchiveEntry(
                name=branch,
                path=bpath,
                kind="dir",
                size=4096,
                permissions="drwxr-xr-x",
                summary=summary,
            )
        )
        child_entries: list[ArchiveEntry] = []
        for cname, ckind, csize in children:
            cpath = f"{bpath}/{cname}"
            child_entries.append(
                ArchiveEntry(
                    name=cname,
                    path=cpath,
                    kind=ckind,
                    size=csize,
                    permissions="drwxr-xr-x" if ckind == "dir" else "-rw-r--r--",
                    summary=f"{branch} {cname}",
                )
            )
            if ckind == "dir":
                dirs[cpath] = [
                    ArchiveEntry(
                        name="README",
                        path=f"{cpath}/README",
                        kind="file",
                        size=256,
                        summary=f"Conceptual directory readme for {cpath}",
                    )
                ]
        dirs[bpath] = child_entries
        docs[f"{bpath}/README"] = f"{branch} - {summary}\nOffline conceptual catalog (network_calls=0).\n"
        docs[f"{bpath}/HEADER.html"] = render_header_html(f"/pub/{branch}", summary, docs[f"{bpath}/README"])

    # Populate /pub/historical/dri/ with CP/M, GSX, GEM, Concurrent DOS, FlexOS, DR-DOS
    dri_items = [
        ("cpm-2.2", "CP/M 2.2 (1979) - BDOS/BIOS layered microcomputer OS"),
        ("gsx-80", "GSX-80/86 (1982) - Device-independent Graphics System Extension"),
        ("gem-1.0", "GEM 1.0 (1985) - VDI + AES graphical desktop environment"),
        ("gem-3.1", "GEM 3.1 (1989) - Beziers, Fontware & Presentation Team"),
        ("concurrent-dos", "Concurrent DOS (1984) - Preemptive multi-user VCONSOLE"),
        ("flexos-286", "FlexOS 286 (1986) - Real-time OS with DEFINE, RWED & pipes"),
        ("dr-dos-6.0", "DR-DOS 6.0 (1991) - TaskMAX multitasking & memory management"),
    ]
    dirs["/pub/historical/dri"] = [
        ArchiveEntry(
            name=name,
            path=f"/pub/historical/dri/{name}",
            kind="dir",
            size=4096,
            permissions="drwxr-xr-x",
            summary=desc,
        )
        for name, desc in dri_items
    ]
    for name, desc in dri_items:
        p = f"/pub/historical/dri/{name}"
        dirs[p] = [
            ArchiveEntry(name="README", path=f"{p}/README", kind="file", size=256, summary=desc)
        ]
        docs[f"{p}/README"] = f"{desc}\n"

    # Root /pub/ metadata docs
    pub_entries.extend(
        [
            ArchiveEntry(name="HEADER.html", path="/pub/HEADER.html", kind="file", size=640, summary="Mirror preamble"),
            ArchiveEntry(name="README", path="/pub/README", kind="file", size=512, summary="Open-Archive taxonomy overview"),
            ArchiveEntry(name="INDEX", path="/pub/INDEX", kind="file", size=1024, summary="13-field package index sample"),
            ArchiveEntry(name="ls-lR", path="/pub/ls-lR", kind="file", size=2048, summary="Recursive mirror listing"),
            ArchiveEntry(name="SHA256SUMS", path="/pub/SHA256SUMS", kind="file", size=512, summary="Manifest checksums"),
        ]
    )
    dirs["/pub"] = pub_entries
    dirs["/"] = [
        ArchiveEntry(name="pub", path="/pub", kind="dir", size=4096, permissions="drwxr-xr-x", summary="Public archive root")
    ]

    sample_index = generate_index(
        [
            {
                "pkgname": "freebsd-base-14.1",
                "portpath": "/pub/FreeBSD/releases",
                "prefix": "/usr/local",
                "comment": "FreeBSD conceptual release index entry",
                "descr": "Offline conceptual FreeBSD metadata entry",
                "maintainer": "archive@zoe-frontier.local",
                "categories": "sysutils bsd",
                "extract_depends": "",
                "patch_depends": "",
                "fetch_depends": "",
                "build_depends": "",
                "run_depends": "pkg-1.21",
                "www": "https://ftpmirror.your.org/pub/FreeBSD/",
            },
            {
                "pkgname": "pkgsrc-meta-2026Q1",
                "portpath": "/pub/pkgsrc/current",
                "prefix": "/usr/pkg",
                "comment": "NetBSD pkgsrc portable build catalog",
                "descr": "Offline conceptual pkgsrc metadata entry",
                "maintainer": "archive@zoe-frontier.local",
                "categories": "pkgtools",
                "extract_depends": "",
                "patch_depends": "",
                "fetch_depends": "",
                "build_depends": "bmake-2024",
                "run_depends": "",
                "www": "https://ftpmirror.your.org/pub/pkgsrc/",
            },
        ]
    )
    ls_lr_text = generate_ls_lr({k: v for k, v in dirs.items() if k in ("/pub", "/pub/FreeBSD", "/pub/historical/dri")})
    readme_root = (
        "Zoe Open-Archive Conceptual Mirror (/pub/)\n"
        "Inspired by https://ftpmirror.your.org/pub/ - strictly offline metadata (network_calls=0).\n"
    )
    docs["/pub/README"] = readme_root
    docs["/pub/HEADER.html"] = render_header_html("Index of /pub/", "Offline Conceptual Archive", readme_root)
    docs["/pub/INDEX"] = sample_index
    docs["/pub/ls-lR"] = ls_lr_text
    docs["/pub/SHA256SUMS"] = generate_sha256sums(
        {
            "README": readme_root.encode("utf-8"),
            "INDEX": sample_index.encode("utf-8"),
            "ls-lR": ls_lr_text.encode("utf-8"),
        }
    )
    return dirs, docs


def _build_default_lineage_nodes() -> dict[str, LineageNode]:
    """Build the canonical acyclic Software-Lineage DAG across DRI, PC-era, BSD, and Zoe."""
    nodes = [
        # DRI OS Lineage
        LineageNode("cpm", "CP/M (Control Program for Microcomputers)", 1974, "Microcomputer", "DRI OS", [], "Gary Kildall's hardware-abstracted BIOS/BDOS/CCP operating system."),
        LineageNode("mpm", "MP/M (Multi-Programming Monitor)", 1979, "Microcomputer", "DRI OS", ["cpm"], "Multi-user, preemptive multitasking CP/M successor."),
        LineageNode("concurrent_dos", "Concurrent DOS", 1984, "PC-Era", "DRI OS", ["mpm"], "Multi-tasking DOS with VCONSOLE virtual screens & CP/M+DOS compatibility."),
        LineageNode("flexos", "FlexOS 286/386", 1986, "PC-Era", "DRI OS", ["concurrent_dos"], "Real-time protected-mode OS introducing DEFINE prefixes, RWED security, and pipes."),
        LineageNode("dr_dos", "DR-DOS", 1988, "PC-Era", "DRI OS", ["concurrent_dos", "flexos"], "Digital Research DOS with TaskMAX, EMM386, and ViewMAX GEM shell."),

        # DRI GUI Lineage
        LineageNode("gsx", "GSX (Graphics System Extension)", 1982, "PC-Era", "DRI GUI", ["cpm"], "Device-independent graphics driver layer (early GKS/VDI ancestor)."),
        LineageNode("xerox_star", "Xerox Star 8010", 1981, "Workstation", "GUI Pioneer", [], "Desktop metaphor, icons, overlapping concepts, and mouse interaction."),
        LineageNode("apple_lisa", "Apple Lisa OS (7/7)", 1983, "Workstation", "Lisa/Mac", ["xerox_star"], "Stationery Pads, Put Away, Set Aside, and per-document infinite undo."),
        LineageNode("macintosh", "Apple Macintosh System", 1984, "PC-Era", "Lisa/Mac", ["apple_lisa"], "Mainstream desktop GUI derived from Lisa & QuickDraw."),
        LineageNode("nextstep", "NeXTSTEP", 1989, "Workstation", "Lisa/Mac", ["xerox_star", "bsd"], "Display PostScript object-oriented workstation OS."),
        LineageNode("gem_1", "GEM 1.0 (Graphics Environment Manager)", 1985, "PC-Era", "DRI GUI", ["gsx", "apple_lisa"], "Digital Research VDI + AES desktop, File Selector, and Window Manager."),
        LineageNode("gem_2", "GEM 2.0", 1986, "PC-Era", "DRI GUI", ["gem_1"], "Dual-window Desktop, GDOS ASSIGN.SYS, WordChart, Graph, and Draw Plus."),
        LineageNode("gem_3", "GEM/3", 1987, "PC-Era", "DRI GUI", ["gem_2"], "Bitstream Fontware outline typography and Desktop Publisher Release 2."),
        LineageNode("gem_3_1", "GEM 3.1", 1989, "PC-Era", "DRI GUI", ["gem_3"], "Native Bezier curves (v_bez), RC/OB extensions, and enhanced GDOS."),
        LineageNode("artline_2", "GEM Artline 2.0", 1990, "PC-Era", "DRI GUI", ["gem_3_1"], "Layered Bezier vector illustration, fountain gradients, and bitmap autotracing."),

        # C64 / Amiga / BeOS Lineage
        LineageNode("c64", "Commodore 64 (KERNAL & SID 6581)", 1982, "8-bit Home", "C64/Amiga", [], "Hardware sprites, 3-voice SID synthesizer with SVF filter, and KERNAL ROM."),
        LineageNode("geos", "Berkeley Softworks GEOS", 1986, "8-bit Home", "C64/Amiga", ["c64", "apple_lisa"], "Graphical OS for C64 with geoWrite/geoPaint on 64 KB RAM."),
        LineageNode("amiga", "Commodore Amiga (Exec + IFF-85 + ARexx)", 1985, "16-bit Home", "C64/Amiga", ["c64"], "Preemptive microkernel Exec, EA IFF-85 chunk files, and ARexx IPC scripting."),
        LineageNode("beos", "BeOS (BFS & Pervasive Multithreading)", 1995, "90s Workstation", "C64/Amiga", ["amiga"], "64-bit database filesystem (BFS) with live indexed attribute queries."),
        LineageNode("hypercard", "HyperCard", 1987, "PC-Era", "Lisa/Mac", ["macintosh"], "Programmable card-and-stack hypermedia authoring system."),

        # Unix / BSD / Open-Archive Lineage
        LineageNode("bsd", "BSD (4.3/4.4BSD)", 1986, "Unix", "BSD/Archive", [], "Berkeley Software Distribution TCP/IP, FFS, and open Unix heritage."),
        LineageNode("386bsd", "386BSD", 1992, "Unix", "BSD/Archive", ["bsd"], "Open-source x86 port of 4.3BSD Net/2."),
        LineageNode("freebsd", "FreeBSD", 1993, "Open-Archive", "BSD/Archive", ["386bsd"], "High-performance BSD OS & Ports INDEX ecosystem mirrored at /pub/FreeBSD/."),
        LineageNode("netbsd", "NetBSD", 1993, "Open-Archive", "BSD/Archive", ["386bsd"], "Portable multi-architecture BSD mirrored at /pub/NetBSD/."),
        LineageNode("pkgsrc", "NetBSD pkgsrc", 1997, "Open-Archive", "BSD/Archive", ["netbsd"], "Cross-platform declarative package system mirrored at /pub/pkgsrc/."),
        LineageNode("debian", "Debian GNU/Linux", 1993, "Open-Archive", "Linux/Archive", [], "Community-governed distribution with dpkg/APT repository pools."),
        LineageNode("ubuntu", "Ubuntu", 2004, "Open-Archive", "Linux/Archive", ["debian"], "Debian-derived Linux distribution mirrored at /pub/ubuntu/."),
        LineageNode("rhel", "Red Hat Enterprise Linux", 2002, "Open-Archive", "Linux/Archive", [], "Enterprise RPM-based Linux lineage."),
        LineageNode("centos", "CentOS / CentOS Stream", 2004, "Open-Archive", "Linux/Archive", ["rhel"], "Community Enterprise OS mirrored at /pub/centos/ and /pub/CentOS-Stream-All/."),
        LineageNode("kiwix", "Kiwix Offline ZIM Archive", 2007, "Open-Archive", "Knowledge Archive", [], "Offline compressed ZIM knowledge distribution at /pub/kiwix/."),
        LineageNode("wikimedia", "Wikimedia Public Dumps", 2005, "Open-Archive", "Knowledge Archive", [], "Open encyclopedia XML/SQL dumps mirrored at /pub/wikimedia/."),

        # Scientific Computing & Zoe Frontier OS
        LineageNode("petsc_1991", "PETSc (1991–1995 Portable Extensible Toolkit)", 1995, "Scientific", "PETSc", [], "Argonne National Lab IS/Vec/Mat/KSP/SNES/TS scientific solver architecture."),
        LineageNode("petsc_release", "PETSc Release Architecture", 2024, "Scientific", "PETSc", ["petsc_1991"], "Modern DMPlex, PC/KSP, SNES, TS, Tao, and PetscOptions stack."),
        LineageNode(
            "zoe_frontier_os",
            "Zoe Creative Intelligence Frontier OS",
            2026,
            "Frontier",
            "Zoe OS",
            ["gem_3_1", "flexos", "amiga", "beos", "hypercard", "freebsd", "petsc_release"],
            "Pure Python 3.14 synthesis of GEM, DRI OS, PC-era revivals, PETSc math, Open-Archive lineage, and 9-sister Honeycomb teamwork.",
            innovations=["VDI/AES/RCS/Fontware", "9-Sister Hex Teamwork", "Pure-stdlib PETSc Suite", "Offline Open-Archive DAG"],
        ),
    ]
    return {n.node_id: n for n in nodes}


class ArchiveCatalog:
    """Offline-safe conceptual mirror catalog and acyclic Software-Lineage DAG."""

    def __init__(self) -> None:
        self._dirs, self._docs = _build_default_catalog_tree()
        self._lineage: dict[str, LineageNode] = _build_default_lineage_nodes()
        self._children: dict[str, list[str]] = {nid: [] for nid in self._lineage}
        for nid, node in self._lineage.items():
            for p in node.parents:
                if p not in self._lineage:
                    raise ValueError(f"Unknown parent {p!r} in lineage node {nid!r}")
                self._children[p].append(nid)
        if not self.is_acyclic():
            raise ValueError("Default Software-Lineage graph contains a cycle")

    @staticmethod
    def normalize_path(path: str) -> str:
        collapsed = re.sub(r"/+", "/", str(path or "/").strip())
        clean = "/" + collapsed.strip("/")
        return "/" if clean == "/" else clean

    def browse(self, path: str = "/pub/") -> list[ArchiveEntry]:
        norm = self.normalize_path(path)
        if norm not in self._dirs:
            raise KeyError(f"Unknown archive path: {path!r}")
        return list(self._dirs[norm])

    def get_doc(self, path: str) -> str:
        norm = self.normalize_path(path)
        if norm in self._docs:
            return self._docs[norm]
        if norm in self._dirs:
            for candidate in ("HEADER.html", "README", "INDEX", "ls-lR", "SHA256SUMS"):
                cpath = f"{norm}/{candidate}".replace("//", "/")
                if cpath in self._docs:
                    return self._docs[cpath]
        raise KeyError(f"Unknown archive document path: {path!r}")

    def metadata(self) -> dict[str, Any]:
        return {
            "source": "https://ftpmirror.your.org/pub/",
            "network_calls": 0,
            "bulk_mirror": False,
            "bulk_downloads": 0,
            "branches": list(CANONICAL_PUB_BRANCHES),
            "lineage_nodes": len(self._lineage),
            **EPISTEMIC_INVARIANTS,
        }

    def is_acyclic(self) -> bool:
        indeg = {nid: len(node.parents) for nid, node in self._lineage.items()}
        q: deque[str] = deque([nid for nid, d in indeg.items() if d == 0])
        visited = 0
        while q:
            cur = q.popleft()
            visited += 1
            for ch in self._children.get(cur, ()):
                indeg[ch] -= 1
                if indeg[ch] == 0:
                    q.append(ch)
        return visited == len(self._lineage)

    def add_lineage_node(self, node: LineageNode) -> None:
        if node.node_id in self._lineage:
            raise ValueError(f"Duplicate lineage node {node.node_id!r}")
        for p in node.parents:
            if p not in self._lineage:
                raise KeyError(f"Unknown parent lineage node {p!r}")
        self._lineage[node.node_id] = node
        self._children[node.node_id] = []
        for p in node.parents:
            self._children[p].append(node.node_id)
        if not self.is_acyclic():
            # Roll back
            for p in node.parents:
                self._children[p].remove(node.node_id)
            self._children.pop(node.node_id, None)
            self._lineage.pop(node.node_id, None)
            raise ValueError(f"Adding lineage node {node.node_id!r} would create a cycle")

    def add_lineage_edge(self, parent_id: str, child_id: str) -> None:
        if parent_id not in self._lineage or child_id not in self._lineage:
            raise KeyError("Both parent_id and child_id must exist in lineage DAG")
        if parent_id == child_id:
            raise ValueError("Cannot add self-edge in lineage DAG")
        # Cycle check: if child can reach parent, adding parent->child creates cycle
        if parent_id in self._collect_descendants(child_id):
            raise ValueError(f"Edge {parent_id!r} -> {child_id!r} would create a cycle")
        if parent_id not in self._lineage[child_id].parents:
            self._lineage[child_id].parents.append(parent_id)
        if child_id not in self._children[parent_id]:
            self._children[parent_id].append(child_id)

    def _collect_ancestors(self, node_id: str) -> list[str]:
        seen: set[str] = set()
        order: list[str] = []
        q: deque[str] = deque(self._lineage[node_id].parents)
        while q:
            cur = q.popleft()
            if cur in seen:
                continue
            seen.add(cur)
            order.append(cur)
            for p in self._lineage[cur].parents:
                if p not in seen:
                    q.append(p)
        return order

    def _collect_descendants(self, node_id: str) -> list[str]:
        seen: set[str] = set()
        order: list[str] = []
        q: deque[str] = deque(self._children.get(node_id, ()))
        while q:
            cur = q.popleft()
            if cur in seen:
                continue
            seen.add(cur)
            order.append(cur)
            for c in self._children.get(cur, ()):
                if c not in seen:
                    q.append(c)
        return order

    def query_lineage(self, node_id: str) -> dict[str, Any]:
        if node_id not in self._lineage:
            raise KeyError(f"Unknown lineage node: {node_id!r}")
        node = self._lineage[node_id]
        ancestors = self._collect_ancestors(node_id)
        descendants = self._collect_descendants(node_id)
        sub_ids = {node_id, *ancestors, *descendants}
        edges: list[tuple[str, str]] = []
        for nid in sorted(sub_ids):
            for ch in self._children.get(nid, ()):
                if ch in sub_ids:
                    edges.append((nid, ch))
        return {
            "node_id": node.node_id,
            "node": node.to_dict(),
            "title": node.title,
            "year": node.year,
            "era": node.era,
            "family": node.family,
            "parents": list(node.parents),
            "children": list(self._children.get(node_id, ())),
            "ancestors": ancestors,
            "descendants": descendants,
            "edges": edges,
            "is_acyclic": True,
            "summary": node.summary,
        }

    def shortest_path(self, src_id: str, dst_id: str) -> list[str]:
        if src_id not in self._lineage or dst_id not in self._lineage:
            raise KeyError("Both src_id and dst_id must exist in lineage DAG")
        if src_id == dst_id:
            return [src_id]
        # Undirected BFS across lineage links
        q: deque[list[str]] = deque([[src_id]])
        seen: set[str] = {src_id}
        while q:
            path = q.popleft()
            cur = path[-1]
            neighbors = list(self._children.get(cur, ())) + list(self._lineage[cur].parents)
            for nxt in neighbors:
                if nxt == dst_id:
                    return path + [nxt]
                if nxt not in seen:
                    seen.add(nxt)
                    q.append(path + [nxt])
        return []

    def timeline(self) -> list[dict[str, Any]]:
        return [
            n.to_dict()
            for n in sorted(self._lineage.values(), key=lambda x: (x.year, x.node_id))
        ]


class OpenArchiveStudio:
    """Interactive Open-Archive Explorer & Software-Lineage Studio (offline-safe)."""

    def __init__(self, catalog: ArchiveCatalog | None = None) -> None:
        self.catalog = catalog if catalog is not None else ArchiveCatalog()
        self.network_calls: int = 0

    def catalog_metadata(self) -> dict[str, Any]:
        meta = self.catalog.metadata()
        meta["network_calls"] = self.network_calls
        return meta

    def browse(self, path: str = "/pub/") -> list[ArchiveEntry]:
        return self.catalog.browse(path)

    def get_doc(self, path: str) -> str:
        return self.catalog.get_doc(path)

    def render_header_html(
        self, title: str, notice: str = "", readme_text: str = ""
    ) -> str:
        return render_header_html(title=title, notice=notice, readme_text=readme_text)

    def parse_ls_lr(self, text: str) -> dict[str, Any]:
        return parse_ls_lr(text)

    def generate_ls_lr(self, dir_map: dict[str, Sequence[ArchiveEntry]]) -> str:
        return generate_ls_lr(dir_map)

    def parse_index(self, text: str) -> dict[str, Any]:
        return parse_index(text)

    def generate_index(self, records: Sequence[dict[str, str]]) -> str:
        return generate_index(records)

    def generate_sha256sums(self, files: dict[str, bytes]) -> str:
        return generate_sha256sums(files)

    def verify_sha256sums(self, manifest: str, files: dict[str, bytes]) -> dict[str, Any]:
        return verify_sha256sums(manifest, files)

    def query_lineage(self, node_id: str) -> dict[str, Any]:
        return self.catalog.query_lineage(node_id)

    def shortest_path(self, src_id: str, dst_id: str) -> list[str]:
        return self.catalog.shortest_path(src_id, dst_id)

    def timeline(self) -> list[dict[str, Any]]:
        return self.catalog.timeline()

    def load_from_dri_path(self, dri_env: DRIEnvironment, logical_path: str) -> str:
        resolved = dri_env.resolve_path(logical_path)
        with open(resolved, "r", encoding="utf-8") as fh:
            return fh.read()

    def render_lineage_to_vdi(
        self, ws: VDIWorkstation, focus_node: str = "gem_3_1"
    ) -> VDIWorkstation:
        info = self.query_lineage(focus_node)
        ancestors = list(reversed(info["ancestors"][:4]))
        descendants = list(info["descendants"][:3])
        chain = [*ancestors, focus_node, *descendants]

        ws.set_coord_mode("RC")
        ws.vswr_mode(MD_REPLACE)
        ws.vs_bkcolor(0)
        ws.v_clrwk()

        ws.vst_color(1)
        ws.vst_height(14)
        ws.vst_alignment(ALI_CENTER, ALI_TOP)
        ws.v_gtext(ws.width // 2, 8, f"Software Lineage DAG: {focus_node}")

        n = len(chain)
        margin_x = 24
        box_w = max(56, min(110, (ws.width - 2 * margin_x - max(0, n - 1) * 16) // max(1, n)))
        box_h = 44
        step_x = (ws.width - 2 * margin_x - box_w) // max(1, n - 1) if n > 1 else 0
        cy = ws.height // 2

        coords: list[tuple[int, int, int, int]] = []
        for idx, nid in enumerate(chain):
            x1 = margin_x + idx * step_x
            y1 = cy - box_h // 2
            x2 = x1 + box_w
            y2 = y1 + box_h
            coords.append((x1, y1, x2, y2))

        # Arrowed edges between consecutive chain nodes
        ws.vsl_color(4)
        ws.vsl_type(LT_SOLID)
        ws.vsl_ends(LE_SQUARED, LE_ARROWED)
        for i in range(len(coords) - 1):
            _, y1, x2, y2 = coords[i]
            nx1, _, _, _ = coords[i + 1]
            mid_y = (y1 + y2) // 2
            ws.v_pline([(x2, mid_y), (nx1, mid_y)])
        ws.vsl_ends(LE_SQUARED, LE_SQUARED)

        # Boxes & labels
        for nid, (x1, y1, x2, y2) in zip(chain, coords):
            node = self.catalog._lineage[nid]
            ws.vsf_interior(FIS_SOLID)
            ws.vsf_color(6 if nid == focus_node else 8)
            ws.vsl_color(1)
            ws.v_rbox(x1, y1, x2, y2)
            ws.vst_color(1)
            ws.vst_height(10)
            ws.vst_alignment(ALI_CENTER, ALI_TOP)
            ws.v_gtext((x1 + x2) // 2, y1 + 8, nid[:12])
            ws.v_gtext((x1 + x2) // 2, y1 + 24, str(node.year))

        ws.vst_alignment(ALI_LEFT, ALI_TOP)
        ws.vst_height(10)
        ws.v_gtext(margin_x, ws.height - 22, info["summary"][:64])
        return ws

    def export_lineage_gem(
        self, focus_node: str = "gem_3_1", width: int = 480, height: int = 240
    ) -> bytes:
        ws = VDIWorkstation(width, height)
        self.render_lineage_to_vdi(ws, focus_node=focus_node)
        return ws.to_gem_bytes()

    def render_archive_report_to_graph(
        self, font_manager: FontManager | None = None
    ) -> GraphDocument:
        rows: list[list[Any]] = []
        for branch in CANONICAL_PUB_BRANCHES[:8]:
            entries = self.browse(f"/pub/{branch}/")
            total_sz = sum(e.size for e in entries)
            rows.append([branch, total_sz])
        g = GraphDocument(font_manager=font_manager)
        g.set_title("Open-Archive /pub/ Branch Footprint")
        g.set_data(["Branch", "MetadataBytes"], rows)
        g.set_chart_type("bar")
        return g


def query_lineage(node_id: str) -> dict[str, Any]:
    """Module-level convenience helper for querying the Software-Lineage DAG."""
    return OpenArchiveStudio().query_lineage(node_id)
