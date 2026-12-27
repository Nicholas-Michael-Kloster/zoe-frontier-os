<p align="center">
  <img src="https://komarev.com/ghpvc/?username=Ablation-Tool&color=grey" alt="Profile views">
</p>

# Zoe Frontier OS (`v0.1.0`)

**Zero-dependency Pure-Python-Stdlib Creative Intelligence Operating System, 12-tab Browser Workbench, GEM Spatial Desktop, and 13-part Folding Workstation CAD Kit** ([nuclide-research.com/ablation](https://www.nuclide-research.com/ablation)).

## Quickstart & Verification

```bash
# Launch the 12-tab interactive browser Workbench (http://127.0.0.1:8780/)
./zoe-frontier serve --port 8780

# Inspect epistemic contract & 9-seat Honeycomb status
./zoe-frontier status --json

# Launch the native Tkinter GEM Spatial Desktop (or pass --headless --json)
./zoe-frontier desktop --tk

# Run offline multi-sister teamwork from the CLI
./zoe-frontier teamwork "Design a GEM VDI diagram" --json

# Run Digital Research CB-80 / CB-86 / GSX samples and compile native targets
./zoe-frontier cb80 run demograf_gsx --gsx-png /tmp/cb80_demograf.png --gsx-gem /tmp/cb80_demograf.gem --json
./zoe-frontier cb80 compile kvm_8086_bcd_probe --target cb86-exe --interlist --json
./zoe-frontier cb80 bcd 12.345 --json

# Verify epistemic/stdlib invariants and run all 278 tests
/usr/bin/python3 -m zoe_frontier_os.docs_library.verify_invariants --json
/home/cowboy/security-tools/bin/python3 -m pytest zoe_frontier_os/tests
```

## Architecture & Dataflow

```text
zoe_frontier_os/cli.py  (./zoe-frontier)
  |
  +-- core/             GEM VDI/AES/GDOS, ZoeMono typeface, ZOEZ2/SHA-384 crypto, KVM sandbox
  +-- desktop/          Tkinter GEM Spatial Desktop + 12-tab Workbench (?embed=1 Obsidian/Bone theme)
  +-- studio/           Radial Kaleidoscope, Logo Turtle, BASIC, Forth, MOS 6581 SID Synth, 6-DOF Flight Sim
  +-- science/          Pure-stdlib PETSc-style IS/Vec/Mat/KSP/SNES/TS/Tao solvers & archive DAG
  +-- teamwork/         9-Sister flat-topped Honeycomb grid & Roundtable capsule engine
  +-- presentation/     GEM WordChart, Draw Plus, Graph, Desktop Publisher & HyperCard stacks
  +-- docs_library/     26 embedded reference manuals & R5 stdlib/epistemic verifier (zero extra .md)
  |
  +---> hardware/       13 watertight binary .STL parts, 8 OpenSCAD sources, 2 .pptx decks & viewer.html
```

## Core Subsystems

| Subsystem | Capabilities & Verified Scope |
| :--- | :--- |
| **1. Digital Research GEM & Presentation Suite** | VDI & GDOS workstation, GEM 3.1 Beziers, `.GEM` metafiles, `.IMG` planar RLE, 12-library AES window manager, `.RSC`/`.RSH`/`.DEF`, GEM WordChart (`11` templates), Draw Plus, GEM Graph (`8` chart types), Desktop Publisher Release 2, and DRI OS abstractions (`DEFINE`, `VCONSOLE`, `RWED`, B-tree ISAM, `SID`, `CP/NET`, Amiga IFF, ARexx). |
| **2. 9-Sister Hexagonal Honeycomb** | Flat-topped hex grid centered on `zoe (0,0)` with outer ring `gemma`, `tosi`, `mono`, `tetra`, `eliza`, `sage`, `flora`, `lumen`, unlimited dynamic petals, BFS hex routing, Roundtable capsules, and offline `$0` teamwork. |
| **3. ZoeMono Typeface & Font Maker** | Mathematically generated `ZoeMono` (`119` glyphs), `ZoeMono Italic`, `11` programming ligatures, live OS font switching, and interactive Bitstream Fontware `.FNT` creation. |
| **4. Creative Studio & PC-Era Revivals** | Deluxe Paint Radial Kaleidoscope (`2-16` fold symmetry, 16-color CLUT), recursive-descent Logo Turtle (`zero eval/exec`, `6` guided lessons), sandboxed 1980s BASIC, Forth, and Digital Research CB-80 / CB-86 / GSX VMs (`cb80_bcd.py` 14-digit packed BCD + bit-15 string ownership, `cb80_compiler.py` multi-user `LOCK`/`UNLOCK` + `COMMON`/`CHAIN`, `cb80_gsx.py` 24 GSX constructs -> `VDIWorkstation`, `cb80_codegen.py` `.REL`/`.COM`+`GENGRAF`/MZ `.EXE`/`.INT` + 16-bit Real-Mode KVM boot sector), multi-track MOS 6581 SID Composer (`.WAV`/`.SIDZ`/`.IFF`), 6-DOF Flight Simulator, and 8 PC-era revivals (`Lisa`, `C64`, `VCONSOLE`, `Amiga`, `BeOS BFS`, `NeXT DPS`, `HyperCard`). |
| **5. PETSc Scientific Suite & Archive** | Pure-stdlib `IS`, `Vec`, `Mat`, `DMDA`/`DMPlex`, `PC`, `KSP` (`CG`/`GMRES`/`BiCGSTAB`), `SNES` (`Bratu`), `TS` (`Heat`), and `Tao` (`Rosenbrock`), plus offline `ls-lR` parser and 34-node `1974-2026` Software-Lineage DAG Explorer. |
| **6. In-OS Embedded Docs (Zero Extra `.md`)** | `28` embedded reference manuals & `57` interactive tutorial steps (including CB-80/CB-86 ABI and GSX Graphics guides) openable inside GEM WordCharts, Publisher pages, or HyperCard stacks, enforced by `verify_invariants.py`. |
| **7. Folding Workstation CAD Kit (`hardware/`)** | `13` watertight binary `.STL` parts (`0` open edges across twist-lock pucks, pen-clicker thrust cam, telescoping mast, tri-screen clamshell cradle, wing hinges, compute blade, and battery base), `8` parametric `.SCAD` files, `cad_kit_preview.png`, `PRINT_GUIDE.txt`, `manifest.json`, interactive `viewer.html`, and 2 `.pptx` prototype decks. |
| **8. Bicameral OS & Intel VT-x Bridge (`core/bicameral_bridge.py`)** | `FrontierBicameralStack` bridging `RTMKernel` (`ccpm_kernel.py` + opt-in 7-plane unified silicon topology), `BicameralVerifierWrapper` (`ccpm_math.py` + Tiny Zoe Q0.15 `INS 0x03` parity), `BicameralLiveController` (`bicameral_live.py`: `adaptive-cascade`, `agy-council`, `silicon-quorum`, `Gemini 4 Neon` `low..xhigh` with automatic `429` `Neon <-> Carbon` failover and zero Hydrogen fallback, 10 clean-room CERN/TIM interlocks, optional 7-engine runtime math bridge, Core-3 `SHA-NI` + zero-heap C99 `libdri_kernel.so` lockstep), `silicon_pack_budget()` (`Iris Xe GT2 Vulkan0` + `AVX-512`), `pixel_companion_status()` (read-only USB Pixel 7, zero eSIM writes), and `RealModeKvmGuest` (`ccpm_kvm_harness.py`) into `DRIEnvironment`, `CPNetBus` (`0xE0` framed SYSDAT broadcast), `AESKernel`/`VDIWorkstation`, and `kvm_sandbox.py` (`auto_flash_allowed=False`, `/boot` SHA-256 verified unchanged). Verify via `PYTHONPATH=. python3 -m pytest tests/test_bicameral_bridge.py`. |

## Repository Layout

```text
zoe-frontier            Executable CLI launcher (serve, status, desktop, teamwork, crypto, docs)
index.html              Flagship web landing hub
playground.html         Live browser playground (Kaleidoscope, Logo, BASIC/Forth, SID)
zoe_frontier_os/        Pure-Python-stdlib OS, studio, science, teamwork, and 278-test suite
hardware/               13 watertight binary .STL parts, 8 .SCAD files, presentations, and viewer.html
README.txt              Plain-text package README referenced by pyproject.toml
```

## Constitutional & Epistemic Invariants

- `advisory_only=True`, `clinical_action_authorized=False`, `cure_claim=False`, `wet_lab_validation_required=True`, `sentience_claimed=False`, `zoe_clone_claimed=False`, `l5_agi_qualified=False`
- `executed=False` (research gates), `flight_control_authorized=False`, `tokens_used=0`

## Attributions & Inspirations

All Zoe Frontier OS software is original pure-Python stdlib implementation honoring the computing pioneers whose ideas inspired these systems: Dan Silva (*Deluxe Paint*), Seymour Papert / Wally Feurzeig / Cynthia Solomon (*Logo*), John G. Kemeny & Thomas E. Kurtz (*Dartmouth BASIC*), Charles H. Moore (*Forth*), Bob Yannes / Rob Hubbard / Martin Galway (*MOS 6581 SID*), Digital Research (*GEM*), subLOGIC (*Flight Simulator II*), and Argonne National Laboratory (*PETSc*).
