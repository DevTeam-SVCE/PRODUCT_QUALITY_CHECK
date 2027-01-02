"""Python API: inspect one photo, with or without a drawing, and get the result in memory.

    from partvision import api, config
    rep = api.inspect("photo.jpg", drawing="dxf_files/part.dxf", tol=0.3)
    rep.data["drawing"]["status_counts"]        # the same content as NAME_report.json
    rep.write("out/")                           # NAME_annotated.png, NAME_measurements.csv, NAME_report.json

    strict = config.make(overrides={"tolerance": {"default_mm": 0.2}})
    rep2 = api.inspect("photo.jpg", drawing="dxf_files/part.dxf", config=strict)   # its own settings

The command line (analyse_part.py), the batch (inspect_all.py) and the live camera all run through inspect().
Options are the command line's, with dashes as underscores (known_mm=["bore=25"], mm_per_px=0.21, shape="round",
segmentation="otsu", mirror="no", ...); python3 analyse_part.py --help lists them.
"""
import json
import os
import re

from . import config as _config
from . import steps as _steps  # noqa: F401  (registers every step)
from .core import Context
from .options import OUTPUT_OPTIONS as _OUTPUT_OPTIONS  # noqa: F401
from .options import defaults as options  # the analysis options with defaults, updated with keyword arguments
from .registry import PIPELINES, run


def _as_config(cfg):
    """None -> the config in effect; a config from config.make() as is; a path -> that JSON file over the
    defaults; a plain dict -> those overrides over the defaults."""
    if cfg is None:
        return _config.current()
    if isinstance(cfg, _config._Cfg):
        return cfg
    if isinstance(cfg, (str, os.PathLike)):
        return _config.make(cfg)
    if isinstance(cfg, dict):
        return _config.make(overrides=cfg)
    raise TypeError(f"config: expected None, a path, a dict or config.make(), got {type(cfg).__name__}")


def load_calibration(image, path=None):
    """The capture.py calibration sidecar of an image (IMAGE_STEM.calib.json, or `path`), or None."""
    p = path or os.path.splitext(image)[0] + ".calib.json"
    if not os.path.isfile(p):
        return None
    with open(p) as f:
        d = json.load(f)
    if not d.get("mm_per_px"):
        return None
    d["_path"] = p
    return d


class Report:
    """The result of inspect(): .data (the JSON report), .ctx (everything measured), .write() for the files."""

    def __init__(self, ctx, opt, cfg, profile):
        self.ctx, self.opt, self.config, self.profile = ctx, opt, cfg, profile
        self._data = None

    @property
    def data(self):
        """The report as written to NAME_report.json (plain JSON types)."""
        if self._data is None:
            from .output import report_dict
            self._data = report_dict(self.ctx)
        return self._data

    @property
    def warnings(self):
        return list(self.ctx.warnings)

    def write(self, outdir, name=None, out_image=None, image=True, data_dir=None, debug_dir=None):
        """Write NAME_annotated.png (or out_image; image=False for none), NAME_measurements.csv and
        NAME_report.json (in data_dir, default outdir). name defaults to the photo's file name.
        Returns the paths written: dict(image=..., csv=..., json=..., debug=...)."""
        from .output import render, write_csv, write_json
        ctx, opt = self.ctx, self.opt
        name = name or re.sub(r"[^A-Za-z0-9._-]+", "_", os.path.splitext(os.path.basename(ctx.path))[0]).strip("_")
        os.makedirs(outdir, exist_ok=True)
        data_dir = data_dir or outdir
        os.makedirs(data_dir, exist_ok=True)
        png = (out_image or os.path.join(outdir, f"{name}_annotated.png")) if image else None
        paths = dict(image=png, csv=os.path.join(data_dir, f"{name}_measurements.csv"),
                     json=os.path.join(data_dir, f"{name}_report.json"), debug=None)
        with _config.use(self.config):
            if png:
                os.makedirs(os.path.dirname(os.path.abspath(png)), exist_ok=True)
                if getattr(ctx, "drawing_model", None):
                    # one image: photo with the drawing overlaid + the drawing's features + per-feature results
                    from .drawing import render_preview
                    from .output import render_panel
                    prev = render_preview(ctx.drawing_model, None, os.path.basename(opt.drawing), caption=False)
                    render_panel(ctx, png, f"{os.path.basename(ctx.path)}  vs  {os.path.basename(opt.drawing)}", prev)
                else:
                    render(ctx, png)
            write_csv(ctx, paths["csv"])
            write_json(ctx, paths["json"])
            if debug_dir:
                os.makedirs(debug_dir, exist_ok=True)
                paths["debug"] = os.path.join(debug_dir, f"{name}_debug.png")
                render(ctx, paths["debug"], debug=True)
        return paths

    def console_lines(self):
        """What the command line prints about the run (before the list of files written)."""
        ctx = self.ctx
        out = [f"profile: {self.profile}  (steps: {', '.join(n for n in ctx.results)})"
               + (f"  skipped (do not apply): {', '.join(ctx.skipped)}" if ctx.skipped else "")]
        out += ctx.summary
        if ctx.dims:
            out.append("lengths available for --known-mm: "
                       + ", ".join(f"{k}={v:.1f}px" for k, v in sorted(ctx.dims.items())))
        out.append(f"\nWARNINGS ({len(ctx.warnings)}):" if ctx.warnings else "\nWARNINGS: none")
        out += [" - " + m for m in ctx.warnings]
        out += ["note: " + m for m in ctx.notes]
        return out


def run_options(image, opt, cfg=None):
    """inspect() with ready-made options (from options() or the command line's parser)."""
    cfg = _as_config(cfg)
    with _config.use(cfg):
        calib = None if opt.ignore_calib else load_calibration(image, getattr(opt, "calib", None))
        opt.calib_mm_per_px = float(calib["mm_per_px"]) if calib and opt.mm_per_px is None else None
        if opt.calib_mm_per_px and opt.calib_fixed_scale:
            opt.mm_per_px = opt.calib_mm_per_px
        ctx = Context(image, opt)
        if calib:
            ctx.data["calibration"] = {k: calib.get(k) for k in ("capture", "reference_frame", "pixel_to_mm",
                                                                 "part_plane", "mm_per_px", "quality", "camera",
                                                                 "homography", "corners")}
            ctx.data["calibration"]["file"] = calib["_path"]
            if opt.calib_mm_per_px:
                ctx.note(f"Scale {opt.calib_mm_per_px:.5f} mm/px from the A4 reference-frame calibration "
                         f"({os.path.basename(calib['_path'])}); valid on the frame's plane"
                         + (f", corrected for a face {calib['part_plane']['height_mm']:g} mm above it."
                            if calib.get("part_plane") else ". A face above that plane measures larger by Z/(Z-h)."))
        if opt.steps:
            names = [s.strip() for s in opt.steps.split(",") if s.strip()]
            profile = "custom"
        else:
            profile = opt.profile
            if profile == "auto":
                profile = "drawing" if opt.drawing else "inspect"
            names = PIPELINES[profile]
        ctx.data["profile"] = profile
        from .report_contract import CONTRACT_VERSION
        ctx.data["report_contract"] = CONTRACT_VERSION
        run(ctx, names)
        ctx.data["steps_run"], ctx.data["steps_skipped"] = list(ctx.results), list(ctx.skipped)
        if calib and opt.calib_mm_per_px and "drawing" in ctx.data:
            from .partmeta import apply_size_check
            apply_size_check(ctx, calib)
    return Report(ctx, opt, cfg, profile)


def inspect(image, drawing=None, *, config=None, **options_):
    """Inspect one photo: against `drawing` (DXF, JSON spec, or optional STEP model) if given, else drawing-free.
    config: None (the config in effect), a config.make() result, a JSON path, or a dict of overrides.
    Other keyword arguments are the command line's options (see options()). Returns a Report."""
    return run_options(image, options(drawing=drawing, **options_), config)
