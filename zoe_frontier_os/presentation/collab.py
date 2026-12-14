"""Presentation Team Teamwork Bridge (F16) - Scrap, ARexx IPC, Sister/Petal Collab & Bundles."""

from __future__ import annotations

import copy
import json
import os
import pathlib
import tempfile
import threading
from typing import Any, Sequence

from zoe_frontier_os.core.aes import AESError, AESKernel
from zoe_frontier_os.core.dri_os import DRIEnvironment, DRIError, iff_encode
from zoe_frontier_os.core.vdi import decode_gem_img, decode_gem_metafile
from zoe_frontier_os.desktop.desktop_shell import DesktopShell
from zoe_frontier_os.teamwork.engine import TeamworkEngine
from zoe_frontier_os.teamwork.seats import SeatRegistry

from .draw_plus import DrawPlusCanvas
from .graph import GraphDocument
from .publisher import PublisherDocument
from .wordchart import WordChartDoc


BUNDLE_FORMATS: tuple[str, ...] = (
    ".PUB",
    ".GEM",
    ".IMG",
    ".WCH",
    ".GRF",
    ".IFF",
    ".JSON",
)

_SCRAP_LOCK = threading.RLock()


def _norm_fmt(fmt: str) -> str:
    try:
        norm = AESKernel._norm_fmt(fmt)
    except AESError as exc:
        raise ValueError(str(exc)) from exc
    ext = norm[1:]
    if not all(ch.isascii() and (ch.isalnum() or ch in ("_", "-")) for ch in ext):
        raise ValueError(f"Invalid scrap format: {fmt!r}")
    return norm


class PresentationCollabHub:
    """Connects 9 sisters + extra petals across WordChart, Draw Plus, Graph & Publisher."""

    def __init__(
        self,
        registry: SeatRegistry | None = None,
        engine: TeamworkEngine | None = None,
        aes: AESKernel | None = None,
        dri: DRIEnvironment | None = None,
        desktop: DesktopShell | None = None,
        scrap_dir: str | pathlib.Path | None = None,
        state_dir: str | pathlib.Path | None = None,
    ) -> None:
        self._explicit_state_dir = (
            pathlib.Path(state_dir) if state_dir is not None else None
        )
        self._explicit_scrap_dir = (
            pathlib.Path(scrap_dir) if scrap_dir is not None else None
        )
        self.registry: SeatRegistry = (
            registry if registry is not None else SeatRegistry()
        )
        self.engine: TeamworkEngine = (
            engine
            if engine is not None
            else TeamworkEngine(registry=self.registry, state_dir=self._resolve_state_dir())
        )
        resolved_scrap = self._resolve_scrap_dir(scrap_dir)
        self.aes: AESKernel = (
            aes if aes is not None else AESKernel(scrap_dir=resolved_scrap)
        )
        if not self.aes.apps:
            self.aes.appl_init()
        self.dri: DRIEnvironment = dri if dri is not None else DRIEnvironment()
        self.desktop: DesktopShell | None = desktop
        self._scrap_log: list[dict[str, Any]] = []
        self._bundles: dict[str, dict[str, Any]] = {}
        self._register_presentation_ipc()

    def _resolve_state_dir(self) -> pathlib.Path:
        if self._explicit_state_dir is not None:
            return self._explicit_state_dir
        env_dir = os.environ.get("ZOE_FRONTIER_STATE_DIR", "").strip()
        if env_dir:
            return pathlib.Path(env_dir)
        return pathlib.Path.home() / ".zoe" / "frontier_os"

    def _resolve_scrap_dir(
        self, explicit: str | pathlib.Path | None = None
    ) -> pathlib.Path:
        if explicit is not None:
            return pathlib.Path(explicit)
        if self._explicit_scrap_dir is not None:
            return self._explicit_scrap_dir
        aes_scrap = getattr(getattr(self, "aes", None), "scrap_dir", None)
        if aes_scrap is not None:
            return pathlib.Path(aes_scrap)
        env_scrap = os.environ.get("ZOE_FRONTIER_SCRAP_DIR", "").strip()
        if env_scrap:
            return pathlib.Path(env_scrap)
        return self._resolve_state_dir() / "scrap"

    @staticmethod
    def _next_helper_alias_for(
        dri: DRIEnvironment, stem: str, reserved: set[str]
    ) -> str:
        idx = 0
        while True:
            cand = f"_{stem}{idx:x}"
            if len(cand) > 10:
                raise DRIError("Exhausted helper DEFINE alias space")
            if (
                cand not in reserved
                and cand not in dri.procdef
                and cand not in dri.sysdef
            ):
                reserved.add(cand)
                return cand
            idx += 1

    def _next_helper_alias(self, stem: str, reserved: set[str]) -> str:
        return self._next_helper_alias_for(self.dri, stem, reserved)

    @classmethod
    def _define_host_prefix_on(
        cls,
        dri: DRIEnvironment,
        alias: str,
        target_path: str | pathlib.Path,
    ) -> bool:
        target_str = str(target_path)
        if len(target_str) <= 128:
            try:
                dri.define_prefix(alias, target_str)
                return True
            except DRIError:
                return False

        clean_alias = alias.strip().rstrip(":")
        stem = clean_alias.lower()[:2] or "p"
        reserved: set[str] = {clean_alias}
        pieces: list[str] = []
        helpers: list[str] = []
        pos = 0
        n = len(target_str)

        while pos < n:
            if not pieces:
                limit = 128
            else:
                try:
                    helper = cls._next_helper_alias_for(dri, stem, reserved)
                except DRIError:
                    return False
                helpers.append(helper)
                limit = 128 - (len(helper) + 1)

            if n - pos <= limit:
                pieces.append(target_str[pos:])
                break

            window_end = pos + limit
            split_idx = max(
                target_str.rfind("/", pos, window_end),
                target_str.rfind("\\", pos, window_end),
            )
            if split_idx < pos:
                return False
            pieces.append(target_str[pos : split_idx + 1])
            pos = split_idx + 1

        if len(pieces) > dri.MAX_DEFINE_DEPTH or not helpers:
            return False

        try:
            dri.define_prefix(helpers[0], pieces[0])
            for idx in range(1, len(pieces) - 1):
                dri.define_prefix(
                    helpers[idx], f"{helpers[idx - 1]}:{pieces[idx]}"
                )
            dri.define_prefix(alias, f"{helpers[-1]}:{pieces[-1]}")
        except DRIError:
            return False
        return True

    def _define_host_prefix(
        self, alias: str, target_path: str | pathlib.Path
    ) -> bool:
        return self._define_host_prefix_on(self.dri, alias, target_path)

    def _register_presentation_ipc(self) -> None:
        bundles_dir = self._resolve_state_dir() / "presentation_bundles"
        self._define_host_prefix("scrap:", self._resolve_scrap_dir(None))
        self._define_host_prefix("gempages:", bundles_dir)
        self.dri.register_port(
            "wordchart",
            lambda cmd, payload: {"app": "wordchart", "cmd": cmd, "ok": True},
        )
        self.dri.register_port(
            "draw_plus",
            lambda cmd, payload: {"app": "draw_plus", "cmd": cmd, "ok": True},
        )
        self.dri.register_port(
            "graph",
            lambda cmd, payload: {"app": "graph", "cmd": cmd, "ok": True},
        )
        self.dri.register_port(
            "publisher",
            lambda cmd, payload: {"app": "publisher", "cmd": cmd, "ok": True},
        )

    def share_via_scrap(
        self,
        fmt: str,
        data: bytes | str,
        seat: str = "zoe",
        validate: bool = False,
    ) -> int:
        self.registry.get_seat(seat)
        norm_fmt = _norm_fmt(fmt)
        raw = data.encode("utf-8") if isinstance(data, str) else bytes(data)

        if validate:
            if norm_fmt == ".GEM":
                decode_gem_metafile(raw)
            elif norm_fmt == ".IMG":
                decode_gem_img(raw)
            elif norm_fmt == ".WCH":
                WordChartDoc.from_dict(json.loads(raw.decode("utf-8")))
            elif norm_fmt == ".GRF":
                GraphDocument.from_dict(json.loads(raw.decode("utf-8")))
            elif norm_fmt == ".PUB":
                PublisherDocument.from_dict(json.loads(raw.decode("utf-8")))

        with _SCRAP_LOCK:
            scrap_dir = getattr(self.aes, "scrap_dir", None)
            if scrap_dir is not None:
                sdir = pathlib.Path(scrap_dir)
                sdir.mkdir(parents=True, exist_ok=True)
                target = sdir / f"SCRAP{norm_fmt}"
                tmp_path: str | None = None
                try:
                    with tempfile.NamedTemporaryFile(
                        mode="wb",
                        dir=str(sdir),
                        prefix=f".tmp_scrap_{norm_fmt.lstrip('.')}_",
                        delete=False,
                    ) as fh:
                        tmp_path = fh.name
                        fh.write(raw)
                        fh.flush()
                    os.replace(tmp_path, target)
                    tmp_path = None
                finally:
                    if tmp_path is not None:
                        try:
                            os.unlink(tmp_path)
                        except OSError:
                            pass
                if hasattr(self.aes, "scrap_store") and hasattr(self.aes, "_scrap_mask"):
                    self.aes.scrap_store[norm_fmt] = raw
                    mask = self.aes._scrap_mask()
                else:
                    mask = self.aes.scrp_write(norm_fmt, raw)
            else:
                mask = self.aes.scrp_write(norm_fmt, raw)

            self._scrap_log.append(
                {"seat": seat, "format": norm_fmt, "bytes": len(raw)}
            )
            return mask

    def read_from_scrap(self, fmt: str) -> bytes:
        norm_fmt = _norm_fmt(fmt)
        with _SCRAP_LOCK:
            scrap_dir = getattr(self.aes, "scrap_dir", None)
            if scrap_dir is not None:
                p = pathlib.Path(scrap_dir) / f"SCRAP{norm_fmt}"
                if p.exists():
                    raw = p.read_bytes()
                    if hasattr(self.aes, "scrap_store") and isinstance(
                        self.aes.scrap_store, dict
                    ):
                        self.aes.scrap_store[norm_fmt] = raw
                    return raw
            res = self.aes.scrp_read(norm_fmt)
            return res if isinstance(res, bytes) else b""

    def run_presentation_teamwork(
        self,
        goal: str,
        seats: Sequence[str] | None = None,
        mode: str = "offline",
        context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        tw = self.engine.invoke(goal, seats=seats, mode=mode, context=context)
        tw_dict = tw.to_dict()

        bundle_dir = self._resolve_state_dir() / "presentation_bundles" / tw.run_id
        bundle_dir.mkdir(parents=True, exist_ok=True)

        # Build collaborative WordChart, Draw Plus, Graph, and Publisher artifacts
        wdoc = WordChartDoc(orientation="landscape")
        wdoc.create_from_template(
            "title_bullets",
            {
                "title": tw.goal[:48],
                "body": [
                    f"{s}: {tw.seat_contributions[s]['role']}"
                    for s in tw.participants
                ],
                "footer": "Zoe Frontier Presentation Team",
            },
        )
        wch_path = bundle_dir / "deck.wch"
        wdoc.save(wch_path)
        wch_gem = bundle_dir / "deck.gem"
        wch_gem.write_bytes(wdoc.export_gem())

        canvas = DrawPlusCanvas(320, 240)
        for idx, s in enumerate(tw.participants):
            canvas.add_shape(
                "circle",
                xc=40 + (idx % 5) * 55,
                yc=70 + (idx // 5) * 90,
                r=18,
                color=(idx % 7) + 1,
            )
            canvas.add_shape(
                "text",
                x=24 + (idx % 5) * 55,
                y=94 + (idx // 5) * 90,
                text=s[:6],
                size=10,
            )
        drw_gem = bundle_dir / "diagram.gem"
        drw_gem.write_bytes(canvas.export_gem())
        drw_img = bundle_dir / "diagram.img"
        drw_img.write_bytes(canvas.export_img())

        graph = GraphDocument()
        graph.set_title("Seat Hex Distance")
        graph.set_data(
            ["Seat", "Participation"],
            [[s, idx + 1] for idx, s in enumerate(tw.participants)],
        )
        graph.set_chart_type("bar")
        grf_path = bundle_dir / "metrics.grf"
        graph.save(grf_path)
        grf_gem = bundle_dir / "metrics.gem"
        grf_gem.write_bytes(graph.export_gem())

        pub = PublisherDocument()
        pub.apply_style("Headline", {"font": "ZoeMono", "size": 16, "bold": True})
        pub.set_footer("Page <$page> of <$lastpage>")
        f1 = pub.add_frame(1, (20, 20, 380, 120), "text", "")
        pub.pour_text(
            [f1],
            f"{tw.goal} - Participants: {', '.join(tw.participants)}",
        )
        pub.add_frame(1, (20, 130, 200, 280), "gem", str(wch_gem))
        pub.add_frame(1, (210, 130, 380, 280), "img", str(drw_img))
        pub.add_frame(2, (20, 20, 380, 240), "gem", str(grf_gem))
        pub_path = bundle_dir / "brief.pub"
        pub.export_pub(pub_path)

        bundle_iff_path = bundle_dir / "bundle.iff"
        bundle_iff = iff_encode(
            "ZPRE",
            [
                ("WCH ", wch_path.read_bytes()),
                ("GEM ", drw_gem.read_bytes()),
                ("IMG ", drw_img.read_bytes()),
                ("GRF ", grf_path.read_bytes()),
                ("PUB ", pub_path.read_bytes()),
            ],
        )
        bundle_iff_path.write_bytes(bundle_iff)

        extra_artifacts = [
            {"kind": "wordchart_wch", "path": str(wch_path)},
            {"kind": "wordchart_gem", "path": str(wch_gem)},
            {"kind": "draw_plus_gem", "path": str(drw_gem)},
            {"kind": "draw_plus_img", "path": str(drw_img)},
            {"kind": "graph_grf", "path": str(grf_path)},
            {"kind": "graph_gem", "path": str(grf_gem)},
            {"kind": "publisher_pub", "path": str(pub_path)},
            {"kind": "presentation_bundle_iff", "path": str(bundle_iff_path)},
        ]
        tw_dict["artifacts"] = tw_dict["artifacts"] + extra_artifacts
        tw_dict["bundle_id"] = tw.run_id
        tw_dict["attributions"] = {
            s: [tw.seat_contributions[s]] for s in tw.participants
        }

        self._bundles[tw.run_id] = {
            "doc_id": tw.run_id,
            "wordchart": wdoc,
            "canvas": canvas,
            "graph": graph,
            "publisher": pub,
            "iff": bundle_iff,
            "attributions": tw_dict["attributions"],
            "dissent_ledger": [],
        }
        return tw_dict

    def merge_sister_contributions(
        self,
        doc_id: str,
        contributions: Sequence[dict[str, Any]],
    ) -> dict[str, Any]:
        if not contributions:
            raise ValueError("contributions cannot be empty")
        attributions: dict[str, list[dict[str, Any]]] = {}
        target_claims: dict[str, list[tuple[str, Any]]] = {}
        dissent_ledger: list[dict[str, Any]] = []

        wch_title: str = str(doc_id)
        wch_col_head: str = ""
        wch_body: list[str] = []
        wch_footer: str = ""
        wch_title_set = False

        canvas = DrawPlusCanvas(320, 240)
        graph = GraphDocument()
        graph.set_title(str(doc_id))
        graph_populated = False
        graph_rows_acc: list[list[Any]] = []
        pub = PublisherDocument()

        for idx, item in enumerate(contributions):
            if not isinstance(item, dict) or "seat" not in item:
                raise ValueError("Each contribution must be a dict with 'seat'")
            seat = str(item["seat"])
            self.registry.get_seat(seat)  # Raises KeyError if unknown

            kind = str(item.get("kind", "note")).lower()
            raw_bytes = item.get("bytes")
            if raw_bytes is not None:
                if kind in ("gem", ".gem", "draw_plus"):
                    decode_gem_metafile(bytes(raw_bytes))
                elif kind in ("img", ".img"):
                    decode_gem_img(bytes(raw_bytes))
                elif kind in ("wch", ".wch", "wordchart"):
                    WordChartDoc.from_dict(json.loads(bytes(raw_bytes).decode("utf-8")))
                elif kind in ("grf", ".grf", "graph"):
                    GraphDocument.from_dict(json.loads(bytes(raw_bytes).decode("utf-8")))
                elif kind in ("pub", ".pub", "publisher"):
                    PublisherDocument.from_dict(json.loads(bytes(raw_bytes).decode("utf-8")))

            rec = copy.deepcopy(item)
            attributions.setdefault(seat, []).append(rec)

            target = item.get("zone") or item.get("frame") or item.get("target")
            if target is not None:
                tkey = str(target)
                val = item.get("content")
                prior = target_claims.setdefault(tkey, [])
                for p_seat, p_val in prior:
                    if p_seat != seat and p_val != val:
                        dissent_ledger.append(
                            {
                                "target": tkey,
                                "seats": [p_seat, seat],
                                "values": [p_val, val],
                                "resolution": "preserved_both_in_ledger",
                            }
                        )
                prior.append((seat, val))

            # Populate composite WordChart (.WCH)
            content = item.get("content")
            zones_payload = item.get("zones") if isinstance(item.get("zones"), dict) else (
                content if isinstance(content, dict) and kind in ("wordchart", "wch", ".wch") else None
            )
            if kind in ("wch", ".wch", "wordchart") and raw_bytes is not None:
                loaded_w = WordChartDoc.from_dict(json.loads(bytes(raw_bytes).decode("utf-8")))
                if loaded_w.zones.get("title"):
                    wch_title = str(loaded_w.zones["title"])
                    wch_title_set = True
                if loaded_w.zones.get("column_head"):
                    wch_col_head = str(loaded_w.zones["column_head"])
                if loaded_w.zones.get("footer"):
                    wch_footer = str(loaded_w.zones["footer"])
                b_val = loaded_w.zones.get("body")
                if isinstance(b_val, list):
                    wch_body.extend(str(x) for x in b_val)
                elif b_val:
                    wch_body.append(str(b_val))
            elif zones_payload is not None:
                if zones_payload.get("title"):
                    wch_title = str(zones_payload["title"])
                    wch_title_set = True
                if zones_payload.get("column_head"):
                    wch_col_head = str(zones_payload["column_head"])
                if zones_payload.get("footer"):
                    wch_footer = str(zones_payload["footer"])
                b_val = zones_payload.get("body")
                if isinstance(b_val, list):
                    wch_body.extend(str(x) for x in b_val)
                elif b_val:
                    wch_body.append(str(b_val))
            elif kind in ("wordchart", "wch", ".wch", "text", "note") or (
                target is not None and kind not in ("gem", ".gem", "img", ".img", "graph", "grf", ".grf")
            ):
                t_lower = str(target).lower() if target is not None else ""
                if t_lower == "title" and content is not None:
                    wch_title = str(content)
                    wch_title_set = True
                elif t_lower in ("column_head", "subtitle") and content is not None:
                    wch_col_head = str(content)
                elif t_lower == "footer" and content is not None:
                    wch_footer = str(content)
                elif isinstance(content, list):
                    wch_body.extend(str(x) for x in content)
                elif content is not None:
                    text_line = (
                        str(content)
                        if kind in ("wordchart", "wch", ".wch")
                        else f"[{seat}] {content}"
                    )
                    wch_body.append(text_line)

            # Populate composite DrawPlusCanvas (.GEM / .IMG)
            if kind in ("gem", ".gem", "draw_plus") and raw_bytes is not None:
                canvas.import_gem(bytes(raw_bytes))
            elif kind in ("img", ".img") and raw_bytes is not None:
                canvas.import_img(bytes(raw_bytes))
            if isinstance(item.get("shapes"), list):
                for sp in item["shapes"]:
                    if isinstance(sp, dict) and "kind" in sp:
                        sp_copy = dict(sp)
                        sp_kind = sp_copy.pop("kind")
                        canvas.add_shape(sp_kind, **sp_copy)
            elif kind in ("draw_plus", "shape") and isinstance(content, dict) and "kind" in content:
                sp_copy = dict(content)
                sp_kind = sp_copy.pop("kind")
                canvas.add_shape(sp_kind, **sp_copy)

            # Populate composite GraphDocument (.GRF)
            if kind in ("graph", "grf", ".grf"):
                if raw_bytes is not None:
                    loaded_g = GraphDocument.from_dict(json.loads(bytes(raw_bytes).decode("utf-8")))
                    graph.title = loaded_g.title
                    graph.subtitle = loaded_g.subtitle
                    graph.chart_type = loaded_g.chart_type
                    graph.set_data(loaded_g.headers, loaded_g.rows)
                    graph.axis_opts.update(loaded_g.axis_opts)
                    graph_populated = True
                elif isinstance(item.get("headers"), (list, tuple)) and isinstance(item.get("rows"), (list, tuple)):
                    graph.set_data(item["headers"], item["rows"])
                    if item.get("chart_type"):
                        graph.set_chart_type(str(item["chart_type"]))
                    graph_populated = True
                elif isinstance(content, dict) and "rows" in content:
                    hdrs = content.get("headers") or ["Label", "Value"]
                    graph.set_data(hdrs, content["rows"])
                    if content.get("chart_type"):
                        graph.set_chart_type(str(content["chart_type"]))
                    graph_populated = True
                elif isinstance(content, (int, float)) and not isinstance(content, bool):
                    graph_rows_acc.append([str(target or seat), float(content)])

            # Integrate into composite publisher document
            y_pos = 20 + (idx % 6) * 45
            frame_txt = (
                f"[{seat}] {content if content is not None else item.get('artifact', kind)}"
            )
            pub.add_frame(
                1 + (idx // 6),
                (20, y_pos, 360, y_pos + 38),
                "text",
                frame_txt,
            )

        wdoc = WordChartDoc()
        wdoc.create_from_template(
            "title_bullets",
            {
                "title": wch_title if wch_title_set else str(doc_id),
                "column_head": wch_col_head,
                "body": wch_body,
                "footer": wch_footer,
            },
        )

        if not canvas.shapes and canvas._base_img is None:
            for c_idx, (s_name, items_list) in enumerate(attributions.items()):
                canvas.add_shape(
                    "text",
                    x=20,
                    y=24 + c_idx * 24,
                    text=f"{s_name}: {len(items_list)}",
                    size=12,
                    color=(c_idx % 7) + 1,
                )

        if not graph_populated:
            if graph_rows_acc:
                graph.set_data(["Series", "Value"], graph_rows_acc)
            else:
                graph.set_data(
                    ["Seat", "Contributions"],
                    [[s, len(items_list)] for s, items_list in attributions.items()],
                )

        bundle_iff = iff_encode(
            "ZPRE",
            [
                ("WCH ", json.dumps(wdoc.to_dict(), sort_keys=True).encode("utf-8")),
                ("GEM ", canvas.export_gem()),
                ("GRF ", json.dumps(graph.to_dict(), sort_keys=True).encode("utf-8")),
                ("PUB ", json.dumps(pub.to_dict(), sort_keys=True).encode("utf-8")),
            ],
        )
        merged = {
            "doc_id": str(doc_id),
            "attributions": attributions,
            "dissent_ledger": dissent_ledger,
            "has_conflicts": bool(dissent_ledger),
            "contributions": [copy.deepcopy(c) for c in contributions],
            "sentience_claimed": False,
            "tokens_used": 0,
            "executed": False,
        }
        self._bundles[str(doc_id)] = {
            "doc_id": str(doc_id),
            "wordchart": wdoc,
            "canvas": canvas,
            "graph": graph,
            "publisher": pub,
            "iff": bundle_iff,
            "attributions": attributions,
            "dissent_ledger": dissent_ledger,
        }
        return merged

    def export_bundle(
        self,
        doc_id: str,
        fmt: str = ".PUB",
        path: str | pathlib.Path | None = None,
    ) -> bytes | str:
        norm_fmt = _norm_fmt(fmt)
        if norm_fmt not in BUNDLE_FORMATS:
            raise ValueError(
                f"Unsupported bundle export format {fmt!r}; expected one of {BUNDLE_FORMATS}"
            )
        bundle = self._bundles.get(str(doc_id))
        if bundle is None:
            raise KeyError(f"Unknown presentation bundle {doc_id!r}")

        if norm_fmt == ".PUB":
            blob = json.dumps(
                bundle["publisher"].to_dict(), indent=2, sort_keys=True
            ).encode("utf-8")
        elif norm_fmt == ".GEM":
            blob = bundle["publisher"].export_gem(1)
        elif norm_fmt == ".IMG":
            blob = bundle["canvas"].export_img()
        elif norm_fmt == ".WCH":
            blob = json.dumps(
                bundle["wordchart"].to_dict(), indent=2, sort_keys=True
            ).encode("utf-8")
        elif norm_fmt == ".GRF":
            blob = json.dumps(
                bundle["graph"].to_dict(), indent=2, sort_keys=True
            ).encode("utf-8")
        elif norm_fmt == ".IFF":
            blob = bytes(bundle["iff"])
        else:
            blob = json.dumps(
                {
                    "doc_id": bundle["doc_id"],
                    "attributions": bundle["attributions"],
                    "dissent_ledger": bundle["dissent_ledger"],
                },
                indent=2,
                sort_keys=True,
            ).encode("utf-8")

        if path is not None:
            p = pathlib.Path(path)
            p.write_bytes(blob)
            return str(p)
        return blob
