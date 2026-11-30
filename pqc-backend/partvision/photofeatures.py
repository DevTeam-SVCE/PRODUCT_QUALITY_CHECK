"""The holes and openings a photo shows, found without any drawing (the analysis steps part, outline, holes, run
as for a part that is not round). Cached per photo and settings: the matcher counts them to judge a candidate
drawing, and the drawing check reports those the drawing does not explain as UNKNOWN."""
import argparse
import os

from . import config

_CACHE = {}


def photo_features(path, segmentation=None, sources=None):
    """dict(items=[hole dicts of the 'holes' step], contours=[their contours, px], L=part length px).
    sources: the hole finder's candidate sources (default: config analysis.holes.sources)."""
    sources = tuple(sources) if sources else None
    key = (os.path.abspath(path), segmentation, sources, id(config.current()))
    if key not in _CACHE:
        from . import steps as _steps  # noqa: F401  (registers every step)
        from .core import Context
        from .registry import run
        ctx = Context(path, argparse.Namespace(shape="other", segmentation=segmentation,
                                               hole_sources=list(sources) if sources else None))
        run(ctx, ["part", "outline", "holes"])
        h = ctx.results["holes"]
        _CACHE[key] = dict(items=h["items"], contours=h["contours"], L=ctx.frame["L"])
    return _CACHE[key]
