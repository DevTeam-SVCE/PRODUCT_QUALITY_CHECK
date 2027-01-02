"""The analysis options: one definition for the command line (cli.py) and the Python API (api.options()).

Every option is an argparse argument; api.options() takes the same names with dashes as underscores.
OUTPUT_OPTIONS are about files written, not the analysis: the API takes them in Report.write() instead.
"""
import argparse

from .registry import PIPELINES

DESCRIPTION = """Measure a flat part photographed top-down on a contrasting background.

Pipelines (--profile):
  inspect  every part, without a drawing: outline + size + cut-ins, then the steps that apply to it. Round parts
           (from the outline, or --shape round): bore, rim + notches, holes on a bolt circle, rings. Every other
           part, and round parts without a bolt circle: holes of any shape and hole patterns.
  drawing  check the part against its drawing (--drawing FILE.dxf, FILE.json, FILE.step or FILE.stp): every drawing feature is
           looked for where it should be and reported OK / DEVIATES / MISSING / CAN'T VERIFY
  auto     'drawing' when --drawing is given, else 'inspect' (default)
Or give an explicit step list with --steps (see --list-steps). Every threshold is in partvision/config.py.

Outputs in OUTDIR, prefixed with --name (default: the image file name):
  NAME_annotated.png, NAME_measurements.csv, NAME_report.json
Check the annotated image before trusting the numbers; self-check failures are listed under WARNINGS."""


OUTPUT_OPTIONS = {"image", "outdir", "name", "out_image", "no_image", "data_dir", "debug_dir", "list_steps", "config"}


def build_parser(default_profile="auto", default_shape="auto"):
    ap = argparse.ArgumentParser(description=DESCRIPTION, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("image", nargs="?")
    ap.add_argument("outdir", nargs="?")
    ap.add_argument("--profile", choices=["auto", *PIPELINES], default=default_profile)
    ap.add_argument("--shape", choices=["auto", "round", "other"], default=default_shape,
                    help="treat the part as round (bore, rim, bolt circle) or not (holes of any shape); "
                         "default: from the measured outline")
    ap.add_argument("--steps", help="comma-separated steps to run, overriding --profile")
    ap.add_argument("--list-steps", action="store_true", help="list available steps and profiles, then exit")
    ap.add_argument("--known-mm", action="append", default=[], metavar="FEATURE=MM",
                    help="real size of a measured feature for scale, e.g. bore=25, bolt=90, outer=110, "
                         "length=120, width=60, hole=8 (the run prints what is available)")
    ap.add_argument("--bore-mm", type=float, default=None, help="shorthand for --known-mm bore=MM")
    ap.add_argument("--pockets", default="", help="BY-EYE pocket estimates 'x,y,r;x,y,r' in source pixels")
    ap.add_argument("--hole-polarity", choices=["dark", "bright"], default="dark",
                    help="blind holes look darker (default) or brighter than the surface")
    ap.add_argument("--drawing", help="DXF, JSON spec, or STEP model (.step/.stp; requires requirements-step.txt)")
    ap.add_argument("--segmentation", default=None, help="part/background separation: auto, edges or otsu "
                    "(default: config segmentation.method)")
    ap.add_argument("--config", default=None, help="JSON file overriding settings in partvision/config.py")
    ap.add_argument("--tol", type=float, default=None,
                    help="tolerance in mm when the drawing has none (default: config tolerance.default_mm)")
    ap.add_argument("--pos-tol", type=float, default=None, help="default position tolerance in mm (default: --tol)")
    ap.add_argument("--detect-pos-tol", type=float, default=None,
                    help="detection tolerance (mm): a feature counts as found if its centre is within "
                         "max(this, half its nominal size) of the drawing position (default: config)")
    ap.add_argument("--detect-size-tol", type=float, default=None,
                    help="detection tolerance (mm): ... and its size within max(this, half its nominal size) "
                         "(default: config)")
    ap.add_argument("--mm-per-px", type=float, default=None,
                    help="fixed scale from a camera calibration; enables absolute size checks against the drawing. "
                         "With a calibration sidecar (IMAGE_STEM.calib.json, written by capture.py) its scale is used "
                         "for the drawing-free analysis and to cross-check the drawing's fitted scale")
    ap.add_argument("--ignore-calib", action="store_true", help="do not read the IMAGE_STEM.calib.json sidecar")
    ap.add_argument("--calib", default=None, metavar="FILE.calib.json",
                    help="the capture calibration sidecar to use instead of IMAGE_STEM.calib.json (the web API passes "
                         "the verified capture's own sidecar this way: its camera geometry corrects the parallax of "
                         "features below the measured face, see drawing_check/parallax.py)")
    ap.add_argument("--calib-fixed-scale", action="store_true",
                    help="also force the sidecar's scale onto the drawing alignment (as --mm-per-px). Off by default: "
                         "the fitted alignment is more robust, and the calibration then checks its absolute scale")
    ap.add_argument("--mirror", choices=["auto", "no", "yes"], default="auto",
                    help="whether the photo shows the mirror image of the drawing view (the other face)")
    ap.add_argument("--name", default=None, help="output file prefix (default: from the image file name)")
    ap.add_argument("--out-image", default=None, help="path of the output image (default: OUTDIR/NAME_annotated.png)")
    ap.add_argument("--no-image", action="store_true", help="write only the CSV and JSON data")
    ap.add_argument("--data-dir", default=None, help="folder for the CSV/JSON data (default: OUTDIR)")
    ap.add_argument("--debug-dir", default=None, help="also write an image with debug overlays here")
    return ap


def defaults(**kw):
    """The analysis options with their defaults (an argparse.Namespace), updated with kw. Unknown names and
    output options raise TypeError."""
    opt = build_parser().parse_args([])
    for k, v in kw.items():
        if not hasattr(opt, k) or k in OUTPUT_OPTIONS:
            raise TypeError(f"unknown option '{k}'. Options: " + ", ".join(sorted(set(vars(opt)) - OUTPUT_OPTIONS)))
        setattr(opt, k, v)
    return opt
