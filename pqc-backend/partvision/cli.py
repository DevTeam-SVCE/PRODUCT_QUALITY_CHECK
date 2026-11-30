"""Command line: analyse_part.py IMAGE OUTDIR [options]   (python3 analyse_part.py --help)
Options are defined in partvision/options.py; the analysis itself is partvision/api.py."""
from . import steps as _steps  # noqa: F401  (registers every step)
from .api import load_calibration  # noqa: F401  (also imported from here by other modules)
from .options import DESCRIPTION, build_parser  # noqa: F401
from .partmeta import apply_size_check as _calibration_scale_check  # noqa: F401  (old name)
from .registry import PIPELINES, STEPS


def main(argv=None, default_profile="auto", default_shape="auto"):
    args = build_parser(default_profile, default_shape).parse_args(argv)
    from . import config
    config.load(args.config)
    if args.list_steps:
        print("steps:")
        for n, s in STEPS.items():
            print(f"  {n:<12} {s['doc']}" + (f"  [needs {', '.join(s['needs'])}]" if s["needs"] else ""))
        print("pipelines:")
        for n, p in PIPELINES.items():
            print(f"  {n:<8} {','.join(p)}")
        return 0
    if not args.image or not args.outdir:
        build_parser().error("IMAGE and OUTDIR are required")
    from .api import run_options
    rep = run_options(args.image, args)
    paths = rep.write(args.outdir, name=args.name, out_image=args.out_image, image=not args.no_image,
                      data_dir=args.data_dir, debug_dir=args.debug_dir)
    for line in rep.console_lines():
        print(line)
    print("\nwrote " + "\n      ".join(p for p in (paths["image"], paths["csv"], paths["json"]) if p))
    return 0
