# calculix-headless-fea

[![License: MIT](https://img.shields.io/badge/wrapper%20scripts-MIT-green.svg)](LICENSE)
![Python](https://img.shields.io/badge/python-3.10%2B-blue.svg)
![Solver](https://img.shields.io/badge/solver-CalculiX%202.22-orange.svg)
![Mesher](https://img.shields.io/badge/mesher-Gmsh%204.15-lightgrey.svg)
![Scope](https://img.shields.io/badge/scope-linear%20static-informational.svg)

Headless linear static FEA from a STEP file, with no commercial licence and no GUI:

**STEP → Gmsh (10-node tetrahedra) → CalculiX `ccx` → results JSON → contour PNGs → PDF report**

One JSON job file in, a verified report out. No node limit, no licence server.

## Verified against analytical theory and ANSYS MAPDL

Cantilever beam 200 × 20 × 20 mm, S235 (E = 210 GPa, ν = 0.3), 1000 N at the tip. Same STEP, same Gmsh settings (4 mm, 11 222 nodes / 6 481 elements).

| Quantity | CalculiX | Analytical | ANSYS MAPDL | Δ analytical | Δ ANSYS |
|---|---|---|---|---|---|
| Tip deflection, Euler-Bernoulli [mm] | 0.95523 | 0.95238 | 0.95523 | +0.30 % | +0.00 % |
| Tip deflection, Timoshenko [mm] | 0.95523 | 0.95967 | 0.95523 | −0.46 % | +0.00 % |
| Far-field σvm, ≥ 20 mm from support [MPa] | 135.4 | 135.0 (6F(L−20)/bh²) | not recorded | +0.29 % | – |
| Support reaction Fy [N] | 1000.000 | 1000.000 | 1000.000 | +0.00 % | +0.00 % |
| Equilibrium error [%] | 2.93e-10 | – | 2.10e-06 | – | – |

Bolted plate 100 × 60 × 10 mm, 4 fixed holes, 5000 N + gravity: maximum displacement **0.022561 mm in both solvers** (+0.00 %), reaction 5003.947 N (CalculiX) vs 5003.977 N (analytical 5000 + ρVg).

The ANSYS values come from an earlier run; ANSYS was **not** re-run for this comparison. They are stored in `examples/*.json` under `rows`. The full tables (mesh convergence, plate stress) are in the example report PDFs that `benchmark.py` generates.

## The singularity trap (read this before trusting a red corner)

Peak von Mises at a fixed face or load edge is a singularity: it grows without bound as you refine the mesh.

| Case | h coarse → fine | Peak σvm [MPa] | Displacement | Far-field σvm [MPa] |
|---|---|---|---|---|
| Beam | 8 → 4 → 2 mm | 151 → 155 → 196 | 0.95417 → 0.95523 → 0.95576 mm | 135.3 → 135.4 → 134.9 |
| Plate | 6 → 3 → 1.5 mm | 127 → 132 → 147 | 0.022298 → 0.022561 → 0.022828 mm | 41.0 → 42.5 → 42.9 |

Displacement and far-field stress converge; the peak does not. That is also why the CalculiX–ANSYS peak-stress difference on the plate (+3.5 % global, +9.7 % excluding support nodes) should be read as "this metric is mesh-dependent", not as a solver match. For design checks use displacement and the far-field value (`stress_exclude_mm` in the job file: peak von Mises measured at least that distance away from support and load faces).

## Install

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate      Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
```

You also need the CalculiX solver (`ccx`, version 2.22 tested), which is not a pip package. Any of these works:

- put `ccx` on your `PATH` (found with `shutil.which`), or
- `--ccx /path/to/ccx`, or `FEM_CCX=/path/to/ccx`, or
- `FREECAD_BIN=/path/to/FreeCAD/bin` (the FreeCAD packages ship `ccx`).

Tested on Windows 11 with Python 3.12, Gmsh 4.15.2 (Python module) and CalculiX 2.22 from a FreeCAD 1.1 package. Linux and macOS are expected to work but are untested here.

## Quickstart

```bash
# list the STEP face IDs (to pick supports / loads by ID)
python fem_coz.py examples/kiris.json --yuzler

# solve: results.json + 3 contour PNGs + ccx files in examples/sonuc_kiris/
python fem_coz.py examples/kiris.json --ccx /path/to/ccx

# PDF report from one or more results.json (--lang en|tr)
python rapor.py examples/sonuc_kiris/results.json --out report.pdf --lang en --client "ACME"

# both example cases + EN/TR verification PDFs
python benchmark.py --ccx /path/to/ccx
```

Useful flags: `--cikti DIR` (output folder), `--cekirdek N` (threads, default 4), `--stil light|dark` (contour background), `--yakinsamasiz` (skip mesh-convergence runs), `--calisma DIR` (scratch root).

`ccx` and Gmsh dislike non-ASCII paths (emoji, accents). The solver runs in a scratch folder, by default `<system temp>/fem_calisma/<job>/`, then copies results back. Set `--calisma` or `FEM_CALISMA` to a short ASCII path if your temp folder has special characters.

PDF reports need Arial (Windows/macOS) or Liberation Sans (Linux); set `REPORT_FONT_DIR` to a font folder if neither is found.

## Job file

```json
{
  "name": "kiris",
  "title": "Cantilever beam, S235, 1 kN tip load",
  "step": "kiris.step",
  "material": "S235",
  "mesh": {"size": 4.0, "convergence": [8.0, 2.0]},
  "fixed": [{"faces": ["x_min"]}],
  "loads": [{"faces": ["x_max"], "force": [0, -1000, 0]}],
  "stress_exclude_mm": 20,
  "output": "sonuc_kiris"
}
```

- Units: mm, N, MPa. `step` may be replaced by `"primitive": {"type": "box", "size": [200, 20, 20]}` (or `"cylinder"`).
- `material`: built-in `S235`, `S355`, `6061-T6`, or a dict `{"name", "E" [MPa], "nu", "rho" [kg/m³], "Sy" [MPa]}`.
- Faces: Gmsh face ID (from `--yuzler`) or `x_min | x_max | y_min | y_max | z_min | z_max`.
- Loads: `force` (total N, spread by area) or `pressure` (+MPa pushes onto the face). Optional `gravity`: `-Z`, `X`, … or `true`.
- Output `results.json` has displacement, von Mises (global, away from supports, far-field), safety factor Sy/σvm, reaction, equilibrium error and mesh-convergence rows.

## Scope (what this does not do)

- Linear static, small deformation, **one** isotropic material.
- No contact, plasticity, buckling, vibration or thermal analysis.
- Multi-body STEP files are merged as bonded (no contact).
- Supports fix all nodes of the selected faces, which creates a stress singularity at their edges (see above).
- `pressure` on an internal interface face of a multi-body model is not supported.
- It is a verified wrapper, not a certified design tool. Check results against hand calculations before relying on them.

## Licensing

- **This repository (scripts and example inputs): MIT**, see [LICENSE](LICENSE).
- **Gmsh and CalculiX are GPL** and are *not* included. They run as separate programs and are only invoked by these scripts. Reports and results you produce with them are yours to use commercially; if you modify and redistribute Gmsh or CalculiX themselves, GPL source obligations apply to you. This is not legal advice; read the licences for large contracts.
- Python libraries (NumPy, SciPy, PyVista/VTK, ReportLab, Pillow) are MIT/BSD-style.
- The `gmsh` pip package bundles the GPL Gmsh library; do not redistribute a bundle that includes it under MIT.

## Files

| File | Purpose |
|---|---|
| `fem_coz.py` | pipeline: mesh, `.inp` writer, `ccx`, `.frd`/`.dat` reader, contour PNGs, `results.json` |
| `rapor.py` | `results.json` → PDF report (ReportLab, EN/TR) |
| `benchmark.py` | solves the two example cases and builds the EN/TR verification PDFs |
| `examples/` | beam and plate jobs (`*.json`) with their STEP files |

Code identifiers and comments are partly Turkish (`yuzler` = faces, `cekirdek` = cores, `calisma` = working dir, `rapor` = report). Report output and this README are English.

## Author

Şeref Kaya, mechanical engineer · [serefkaya.info](https://serefkaya.info/)
