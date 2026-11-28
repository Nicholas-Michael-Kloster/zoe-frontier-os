"""Unit & integration tests for Milestone M4 — Creative Studio & PC-Era Revivals (F17–F20)."""

from __future__ import annotations

import io
import math
import os
import pathlib
import struct
import tempfile
import unittest
import wave

from zoe_frontier_os.core.dri_os import iff_decode
from zoe_frontier_os.core.vdi import (
    VDIWorkstation,
    decode_gem_img,
    decode_gem_metafile,
)
from zoe_frontier_os.presentation.collab import PresentationCollabHub
from zoe_frontier_os.presentation.draw_plus import DrawPlusCanvas
from zoe_frontier_os.teamwork.seats import SeatRegistry
from zoe_frontier_os.studio import (
    DrawingStudio,
    FlightSim,
    FlightState,
    PAT_COUNT,
    PAT_FILE_SIZE,
    PCRevivalsWorkbench,
    SIDEngine,
    VIC2Compositor,
)


class _IsolatedEnvMixin:
    """Provides a hermetic temporary environment for each test case."""

    def setUp(self) -> None:
        super().setUp()
        self._tmpdir = tempfile.TemporaryDirectory()
        self.tmp = pathlib.Path(self._tmpdir.name)
        self._env_backup = os.environ.copy()
        overrides = {
            "HOME": str(self.tmp / "home"),
            "HONEYCOMB_CONFIG_DIR": str(self.tmp / "config"),
            "HONEYCOMB_REGISTRY_PATH": str(self.tmp / "config" / "honeycomb_rooms.json"),
            "HONEYCOMB_ROUNDTABLES_DIR": str(self.tmp / "roundtables"),
            "ZOE_FRONTIER_HOME": str(self.tmp / "workspace"),
            "ZOE_FRONTIER_STATE_DIR": str(self.tmp / "state"),
            "ZOE_FRONTIER_SCRAP_DIR": str(self.tmp / "scrap"),
            "ZOE_FRONTIER_SNAPSHOT_DIR": str(self.tmp / "snapshots"),
        }
        for key, val in overrides.items():
            pathlib.Path(val).parent.mkdir(parents=True, exist_ok=True)
            if key != "HONEYCOMB_REGISTRY_PATH":
                pathlib.Path(val).mkdir(parents=True, exist_ok=True)
            os.environ[key] = val

    def tearDown(self) -> None:
        os.environ.clear()
        os.environ.update(self._env_backup)
        self._tmpdir.cleanup()
        super().tearDown()


def _wav_rms(wav_bytes: bytes) -> tuple[int, int, float]:
    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        sr = wf.getframerate()
        n = wf.getnframes()
        frames = wf.readframes(n)
    samples = struct.unpack(f"<{n}h", frames) if n else ()
    rms = math.sqrt(sum(s * s for s in samples) / max(1, len(samples)))
    return sr, n, rms


class TestSIDMusicMakerF17(_IsolatedEnvMixin, unittest.TestCase):
    def test_empty_engine_silent_and_3_voices_nonzero(self) -> None:
        sid = SIDEngine(sample_rate=22050)
        silent_wav = sid.render_wav_bytes(0.1)
        sr, nframes, rms = _wav_rms(silent_wav)
        self.assertEqual(sr, 22050)
        self.assertGreater(nframes, 2000)
        self.assertEqual(rms, 0.0)

        sid.set_voice(0, waveform="triangle", freq=220.0, adsr=(0.0, 0.0, 1.0, 0.0))
        sid.set_voice(1, waveform="sawtooth", freq=330.0, adsr=(0.01, 0.05, 0.7, 0.1))
        sid.set_voice(2, waveform="pulse", freq=440.0, pw=0.25)
        wav = sid.render_wav_bytes(0.25)
        _, _, active_rms = _wav_rms(wav)
        self.assertGreater(active_rms, 100.0)

    def test_sync_ring_mod_noise_and_high_q_svf(self) -> None:
        s_plain = SIDEngine(sample_rate=22050)
        s_plain.set_voice(0, waveform="triangle", freq=220.0, sync=False, ring_mod=False)
        s_plain.set_voice(2, waveform="sawtooth", freq=311.0)
        w_plain = s_plain.render_wav_bytes(0.2)

        s_mod = SIDEngine(sample_rate=22050)
        s_mod.set_voice(0, waveform="triangle", freq=220.0, sync=True, ring_mod=True)
        s_mod.set_voice(2, waveform="sawtooth", freq=311.0)
        w_mod = s_mod.render_wav_bytes(0.2)
        self.assertNotEqual(w_plain, w_mod)

        # Deterministic LFSR noise + high-Q SVF stability
        s_noise = SIDEngine(sample_rate=22050)
        s_noise.set_voice(0, waveform="noise", freq=800.0)
        s_noise.set_filter("BP", cutoff=10000.0, resonance=0.99)
        w_n1 = s_noise.render_wav_bytes(0.15)
        s_noise2 = SIDEngine(sample_rate=22050)
        s_noise2.set_voice(0, waveform="noise", freq=800.0)
        s_noise2.set_filter("BP", cutoff=10000.0, resonance=0.99)
        w_n2 = s_noise2.render_wav_bytes(0.15)
        self.assertEqual(w_n1, w_n2)
        self.assertGreater(_wav_rms(w_n1)[2], 10.0)

    def test_tracker_save_load_vdi_and_sisters(self) -> None:
        sid = SIDEngine(sample_rate=22050)
        mapping = sid.assign_sister_voices()
        self.assertGreaterEqual(len(mapping), 9)
        sid.set_filter("LP", cutoff=1800.0, resonance=0.4)
        sid.add_pattern(
            "lead",
            [(0, "C4", "pulse"), (1, "E4", "pulse"), (2, "G4", "triangle"), (3, "REST", "off")],
        )
        sidz_path = self.tmp / "jam.sidz"
        iff_path = self.tmp / "jam.iff"
        sid.save_score(sidz_path)
        sid.save_score(iff_path)

        form_type, chunks = iff_decode(iff_path.read_bytes())
        self.assertEqual(form_type, "ZSID")
        self.assertGreaterEqual(len(chunks), 4)

        sid2 = SIDEngine()
        sid2.load_score(sidz_path)
        self.assertEqual(sid2.render_wav_bytes(0.2), sid.render_wav_bytes(0.2))

        sid3 = SIDEngine()
        sid3.load_score(iff_path)
        self.assertEqual(sid3.render_wav_bytes(0.2), sid.render_wav_bytes(0.2))

        ws = VDIWorkstation(240, 120)
        sid.render_waveform_to_vdi(ws)
        self.assertTrue(ws.to_png_bytes().startswith(b"\x89PNG"))
        ws_spec = VDIWorkstation(240, 120)
        sid.render_spectrum_to_vdi(ws_spec)
        self.assertTrue(ws_spec.to_png_bytes().startswith(b"\x89PNG"))

        hub = PresentationCollabHub()
        hub.share_via_scrap(".IFF", iff_path.read_bytes(), seat="lumen")
        self.assertEqual(hub.read_from_scrap(".IFF"), iff_path.read_bytes())

    def test_boundaries_rejected(self) -> None:
        with self.assertRaises(ValueError):
            SIDEngine(sample_rate=0)
        sid = SIDEngine(sample_rate=22050)
        with self.assertRaises(ValueError):
            sid.render_wav_bytes(-0.5)
        with self.assertRaises((ValueError, IndexError)):
            sid.set_voice(99, waveform="pulse", freq=440.0)
        with self.assertRaises(ValueError):
            sid.set_voice(0, waveform="ultrasonic", freq=440.0)
        with self.assertRaises(ValueError):
            sid.set_filter("hyperpass", cutoff=500.0, resonance=0.5)
        bad = self.tmp / "bad.sidz"
        bad.write_bytes(b"CORRUPT_SIDZ")
        with self.assertRaises(ValueError):
            sid.load_score(bad)

    def test_step_ticks_timing_load_dict_validation_and_registry(self) -> None:
        s4 = SIDEngine(sample_rate=22050, bpm=120.0)
        s4.add_pattern("p", [(0, "C4", "pulse"), (1, "E4", "pulse")], step_ticks=4)
        s16 = SIDEngine(sample_rate=22050, bpm=120.0)
        s16.add_pattern("p", [(0, "C4", "pulse"), (1, "E4", "pulse")], step_ticks=16)
        self.assertNotEqual(s4.render_samples(0.5), s16.render_samples(0.5))

        # Validation in load_dict rejects missing/corrupt fields with ValueError
        for mutator in (
            lambda d: d.pop("sample_rate"),
            lambda d: d["voices"][0].__setitem__("waveform", "bogus_wave"),
            lambda d: d["voices"][0].__setitem__("freq", float("nan")),
            lambda d: d["voices"][0].__setitem__("pw", float("inf")),
            lambda d: d["voices"][0].__setitem__("adsr", [0.01, -0.1, 0.5, 0.1]),
            lambda d: d["filter"].__setitem__("mode", "HYPER"),
            lambda d: d["patterns"][0]["steps"][0].__setitem__("waveform", "bad"),
        ):
            payload = s4.to_dict()
            mutator(payload)
            target = SIDEngine(sample_rate=22050)
            target.set_voice(0, waveform="triangle", freq=330.0)
            with self.assertRaises(ValueError):
                target.load_dict(payload)
            # Failed load must not corrupt existing engine state
            self.assertEqual(target.voices[0].freq, 330.0)

        # In-memory SeatRegistry with dynamic petal works without disk sync
        reg = SeatRegistry(registry_path=self.tmp / "custom_rooms.json")
        reg.add_petal("nova_petal", 2, 0, "teal", "synth")
        mapping = s4.assign_sister_voices(["zoe", "nova_petal"], registry=reg)
        self.assertEqual(mapping, {0: "zoe", 1: "nova_petal"})
        self.assertEqual(s4.voices[1].seat, "nova_petal")


class TestDrawingStudioF18(_IsolatedEnvMixin, unittest.TestCase):
    def test_c64_sprites_frames_flood_fill_and_layers(self) -> None:
        studio = DrawingStudio()
        studio.new_sprite(24, 21, mode="hires")
        for x in range(4, 12):
            studio.set_pixel(x, 4, 1)
            studio.set_pixel(x, 12, 1)
        for y in range(4, 13):
            studio.set_pixel(4, y, 1)
            studio.set_pixel(11, y, 1)
        filled = studio.flood_fill(7, 8, 1)
        self.assertGreater(filled, 10)
        self.assertEqual(studio.flood_fill(7, 8, 1), 0)

        c64_raw = studio.export_c64_bytes()
        self.assertEqual(len(c64_raw), 63)
        studio2 = DrawingStudio()
        studio2.import_c64_bytes(c64_raw, mode="hires")
        self.assertEqual(studio2.get_pixel(7, 8), 1)

        # Animation frames + sister co-drawing layers
        f1 = studio.add_frame(copy_current=True)
        self.assertEqual(f1, 1)
        studio.select_frame(0)
        studio.set_active_layer("flora")
        studio.set_pixel(1, 1, 2)
        studio.set_active_layer("lumen")
        studio.set_pixel(2, 2, 3)
        comp = studio.composite_pixels()
        self.assertEqual(comp[1][1], 2)
        self.assertEqual(comp[2][2], 3)

    def test_pat_codec_gradients_trace_and_draw_plus_bridge(self) -> None:
        patterns = [
            [[(x ^ y) & 0x0F for x in range(16)] for y in range(16)]
            for _ in range(PAT_COUNT)
        ]
        blob = DrawingStudio.encode_pat_bytes(patterns)
        self.assertEqual(len(blob), PAT_FILE_SIZE)
        decoded = DrawingStudio.decode_pat_bytes(blob)
        self.assertEqual(decoded[0][5][9], (5 ^ 9) & 0x0F)
        with self.assertRaises(ValueError):
            DrawingStudio.decode_pat_bytes(b"short")

        studio = DrawingStudio()
        studio.new_sprite(32, 32, mode="multicolor")
        self.assertEqual(studio.trace_to_vector(), [])
        studio.add_gradient(
            (0, 0, 31, 31),
            stops=[(0.0, 1), (1.0, 3)],
            kind="radial",
            gradation="log",
        )
        paths = studio.trace_to_vector(fit_bezier=True)
        self.assertGreaterEqual(len(paths), 1)
        self.assertIn("bezier_pts", paths[0])

        img_bytes = studio.export_img()
        meta_img = decode_gem_img(img_bytes)
        self.assertEqual((meta_img["width"], meta_img["height"]), (32, 32))
        self.assertEqual(meta_img["planes"], 4)

        gem_bytes = studio.export_gem()
        meta_gem = decode_gem_metafile(gem_bytes)
        self.assertGreaterEqual(len(meta_gem["records"]), 1)

        dp_canvas = DrawPlusCanvas(32, 32)
        dp_canvas.import_gem(gem_bytes)
        self.assertTrue(dp_canvas.shapes)

        ws = VDIWorkstation(300, 300)
        studio.render_fat_bits(ws, zoom=6)
        self.assertTrue(ws.to_png_bytes().startswith(b"\x89PNG"))

    def test_boundaries_rejected(self) -> None:
        studio = DrawingStudio()
        with self.assertRaises(ValueError):
            studio.new_sprite(0, 0, mode="hires")
        with self.assertRaises(IndexError):
            studio.set_pixel(-1, 99, 1)
        with self.assertRaises(ValueError):
            studio.add_gradient((0, 0, 10, 10), stops=[(0.5, 1)])
        with self.assertRaises(ValueError):
            studio.import_img(b"\xff\xff\x00\x00")

    def test_draw_plus_gem_pixel_accurate_roundtrip(self) -> None:
        ds = DrawingStudio(16, 16, mode="multicolor")
        for y in range(2, 10):
            for x in range(2, 10):
                ds.set_pixel(x, y, 3)
        ds.set_pixel(14, 14, 5)
        ds.set_active_layer("lumen")
        ds.set_pixel(4, 4, 2)

        dp = ds.to_draw_plus()
        ws = VDIWorkstation(16, 16)
        dp.render_to_vdi(ws)
        nonzero = sum(1 for p in ws.framebuffer if p != 0)
        self.assertEqual(nonzero, 65)

        ws_gem = VDIWorkstation(16, 16)
        ws_gem.load_gem_bytes(ds.export_gem())
        self.assertEqual(ws_gem.framebuffer, ws.framebuffer)

        ds2 = DrawingStudio()
        ds2.from_draw_plus(dp)
        comp = ds.composite_pixels()
        for y in range(16):
            for x in range(16):
                self.assertEqual(ds2.get_pixel(x, y), comp[y][x])

        # Gradient with an erased 0 pixel preserves the 0 pixel after roundtrip
        ds_grad = DrawingStudio(20, 20, mode="multicolor")
        ds_grad.add_gradient((0, 0, 19, 19), stops=[(0.0, 1), (1.0, 4)])
        ds_grad.set_pixel(7, 7, 0)
        ds_grad2 = DrawingStudio()
        ds_grad2.from_draw_plus(ds_grad.to_draw_plus())
        self.assertEqual(ds_grad2.get_pixel(7, 7), 0)
        self.assertEqual(ds_grad2.get_pixel(0, 0), ds_grad.get_pixel(0, 0))
        self.assertEqual(ds_grad2.get_pixel(19, 19), ds_grad.get_pixel(19, 19))

    def test_trace_jacob_criterion_hollow_holes_and_c64_multicolor_width(self) -> None:
        # Thin V-shaped component must trace both arms via Jacob's criterion
        ds_v = DrawingStudio(12, 12, mode="hires")
        for px, py in [(5, 1), (6, 2), (7, 3), (4, 2), (3, 3)]:
            ds_v.set_pixel(px, py, 1)
        v_contours = ds_v.trace_to_vector(precision=100)
        self.assertEqual(len(v_contours), 1)
        pts_int = {(int(round(px)), int(round(py))) for px, py in v_contours[0]["pts"]}
        self.assertIn((7, 3), pts_int)
        self.assertIn((3, 3), pts_int)

        # Hollow square traces outer CW contour and inner CCW hole contour
        ds_hole = DrawingStudio(16, 16, mode="hires")
        for y in range(3, 13):
            for x in range(3, 13):
                if not (6 <= x <= 9 and 6 <= y <= 9):
                    ds_hole.set_pixel(x, y, 1)
        h_contours = ds_hole.trace_to_vector(precision=100)
        self.assertGreaterEqual(len(h_contours), 2)
        outers = [c for c in h_contours if c.get("outer") and not c.get("hole")]
        holes = [c for c in h_contours if c.get("hole") and not c.get("outer")]
        self.assertEqual(len(outers), 1)
        self.assertEqual(len(holes), 1)
        self.assertGreater(DrawingStudio._signed_area_2(outers[0]["pts"]), 0.0)
        self.assertLess(DrawingStudio._signed_area_2(holes[0]["pts"]), 0.0)

        # Blank canvas remains empty
        self.assertEqual(DrawingStudio(12, 12, mode="hires").trace_to_vector(), [])

        # Default 24x21 multicolor preserves x >= 12 while 12x21 roundtrips 1:1
        ds_default = DrawingStudio()
        ds_default.set_pixel(15, 10, 2)
        c64_24 = ds_default.export_c64_bytes()
        self.assertTrue(any(b != 0 for b in c64_24))

        ds_12 = DrawingStudio(12, 21, mode="multicolor")
        ds_12.set_pixel(11, 20, 3)
        c64_12 = ds_12.export_c64_bytes()
        ds_12_back = DrawingStudio()
        ds_12_back.import_c64_bytes(c64_12, mode="multicolor")
        self.assertEqual(ds_12_back.get_pixel(11, 20), 3)


class TestFlightSimF19(_IsolatedEnvMixin, unittest.TestCase):
    def test_takeoff_turn_stall_recovery_and_render(self) -> None:
        self.assertIn("airborne", FlightSim.__init__.__code__.co_varnames)
        sim = FlightSim(dt=0.02)
        sim.set_controls(throttle=1.0, elevator=0.0, aileron=0.0, rudder=0.0, flaps=0.1, gear=True)
        st_roll = sim.step(80)
        self.assertGreater(st_roll["airspeed"], 10.0)
        sim.set_controls(throttle=1.0, elevator=0.4, aileron=0.0, rudder=0.0, flaps=0.1, gear=True)
        st_climb = sim.step(120)
        self.assertGreater(st_climb.z, 0.0)

        sim.set_controls(throttle=0.85, elevator=0.1, aileron=0.35, rudder=0.1, flaps=0.0, gear=False)
        st_turn = sim.step(40)
        self.assertGreater(abs(st_turn.phi), 0.0)

        sim.set_controls(throttle=0.0, elevator=1.0, aileron=0.0, rudder=0.0, flaps=0.0, gear=False)
        stalled = any(sim.step(1).stalled for _ in range(300))
        self.assertTrue(stalled)

        sim.set_controls(throttle=1.0, elevator=-0.5, aileron=0.0, rudder=0.0, flaps=0.0, gear=False)
        st_rec = sim.step(100)
        self.assertFalse(st_rec.crashed)

        ws = VDIWorkstation(480, 360)
        sim.render_cockpit_and_3d(ws)
        self.assertTrue(ws.to_png_bytes().startswith(b"\x89PNG"))
        self.assertGreaterEqual(len(decode_gem_metafile(ws.to_gem_bytes())["records"]), 5)

    def test_dive_crash_drag_atmosphere_and_boundaries(self) -> None:
        s_div = FlightSim(dt=0.02, airborne=True)
        s_div.set_controls(1.0, -1.0, 0.0, 0.0, 0.0, False)
        st_div = s_div.step(400)
        self.assertTrue(st_div.crashed)
        self.assertEqual(st_div.z, 0.0)
        self.assertTrue(math.isfinite(st_div.airspeed))

        s_clean = FlightSim(dt=0.02)
        s_clean.set_controls(0.7, 0.0, 0.0, 0.0, 0.0, False)
        s_dirty = FlightSim(dt=0.02)
        s_dirty.set_controls(0.7, 0.0, 0.0, 0.0, 1.0, True)
        self.assertLessEqual(s_dirty.step(50).airspeed, s_clean.step(50).airspeed)

        rho = s_clean.air_density(50000.0)
        self.assertTrue(math.isfinite(rho) and rho >= 0.0)

        with self.assertRaises(ValueError):
            FlightSim(dt=0.0)
        with self.assertRaises(ValueError):
            s_clean.step(-1)
        self.assertIsInstance(FlightState(), FlightState)

    def test_ground_rest_no_oscillation_and_gentle_gear_up_touchdown(self) -> None:
        sim_rest = FlightSim(dt=0.02)
        st_rest = sim_rest.step(20)
        self.assertEqual(st_rest.u, 0.0)
        self.assertEqual(st_rest.airspeed, 0.0)

        sim_belly = FlightSim(dt=0.02, airborne=True)
        sim_belly.state.z = 0.05
        sim_belly.state.u = 20.0
        sim_belly.state.w = 1.0
        sim_belly.state.theta = -0.02
        sim_belly.set_controls(throttle=0.0, elevator=-0.05, gear=False)
        st_td = sim_belly.step(10)
        self.assertTrue(st_td.on_ground)
        self.assertTrue(st_td.gear_collapsed)


class TestPCRevivalsF20(_IsolatedEnvMixin, unittest.TestCase):
    def test_all_revivals_live_and_vic2_collisions(self) -> None:
        wb = PCRevivalsWorkbench()
        revivals = wb.list_revivals()
        self.assertGreaterEqual(len(revivals), 8)
        for item in revivals:
            res = wb.run_revival_demo(item["id"], {})
            self.assertTrue(res["ok"], f"{item['id']} failed: {res}")
            self.assertTrue(res["artifacts"])
            self.assertNotIn("TODO", str(res))

        # VIC-II collision registers clear on read
        ds = DrawingStudio(24, 21, mode="hires")
        ds.set_pixel(0, 0, 1)
        spr = ds.export_c64_bytes()
        vic = VIC2Compositor(80, 60)
        vic.draw_bg_rect(10, 10, 15, 15, 2)
        vic.attach_sprite(0, 10, 10, spr, color=1)
        vic.attach_sprite(1, 10, 10, spr, color=3)
        vic.render_frame()
        self.assertNotEqual(vic.read_d01e(), 0)
        self.assertEqual(vic.read_d01e(), 0)
        self.assertNotEqual(vic.read_d01f(), 0)
        self.assertEqual(vic.read_d01f(), 0)

    def test_unknown_and_invalid_params_handled(self) -> None:
        wb = PCRevivalsWorkbench()
        with self.assertRaises(KeyError):
            wb.inspect_revival("nonexistent_era")
        with self.assertRaises(KeyError):
            wb.run_revival_demo("nonexistent_era", {})
        bad_bfs = wb.run_revival_demo("beos_bfs", {"query": "INVALID === SYNTAX"})
        self.assertFalse(bad_bfs["ok"])
        bad_arexx = wb.run_revival_demo("amiga_iff_arexx", {"command": "", "target": "missing_port"})
        self.assertFalse(bad_arexx["ok"])

        bad_sid_neg = wb.run_revival_demo("c64_sid", {"duration_sec": -1.0})
        self.assertFalse(bad_sid_neg["ok"])
        self.assertEqual(bad_sid_neg["artifacts"], [])
        bad_sid_str = wb.run_revival_demo("c64_sid", {"duration_sec": "bad"})
        self.assertFalse(bad_sid_str["ok"])
        self.assertEqual(bad_sid_str["artifacts"], [])

        vic = VIC2Compositor(80, 60)
        vic.attach_sprite(0, 10, 10, b"\x01" * 63, color=1)
        vic.attach_sprite(0, 24, 18, b"\x02" * 63, color=4)
        self.assertEqual(len(vic.sprites), 1)
        self.assertEqual(vic.sprites[0]["x"], 24)
        self.assertEqual(vic.sprites[0]["color"], 4)


if __name__ == "__main__":
    unittest.main()
