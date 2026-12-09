"""Which product model and face a library drawing belongs to (product_models.json next to dxf_files/).

Identification picks a drawing (one face of a part); this maps that drawing to its product model, so a result can
say "Square model, front face" and so an ambiguity between two faces of the same product is told apart from an
ambiguity between two products. The file holds no tolerances.

    from partvision import products
    products.product_of("box_front.dxf")   # {"model": "square", "label": "Square model", "face": "front face ..."}
"""
import json
import os

DEFAULT_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "product_models.json")
SCHEMA = "pqc-product-models/1"
_CACHE = {}


class ProductModelsError(ValueError):
    pass


def load(path=None):
    """{drawing file name (lower case): {"model", "label", "face"}}; {} when the file does not exist."""
    path = os.path.abspath(path or os.environ.get("PQC_PRODUCT_MODELS_FILE") or DEFAULT_PATH)
    try:
        stamp = os.stat(path).st_mtime_ns
    except FileNotFoundError:
        return {}
    if _CACHE.get(path, (None,))[0] == stamp:
        return _CACHE[path][1]
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict) or data.get("schema") != SCHEMA or not isinstance(data.get("models"), dict):
        raise ProductModelsError(f"{path}: expected {{'schema': '{SCHEMA}', 'models': {{...}}}}")
    out = {}
    for key, spec in data["models"].items():
        drawings = spec.get("drawings") if isinstance(spec, dict) else None
        if not isinstance(drawings, dict) or not drawings:
            raise ProductModelsError(f"{path}: model '{key}' needs a non-empty 'drawings' mapping")
        for name, face in drawings.items():
            if name.lower() in out:
                raise ProductModelsError(f"{path}: drawing '{name}' is listed under two models")
            out[name.lower()] = {"model": key, "label": str(spec.get("label") or key), "face": str(face)}
    _CACHE[path] = (stamp, out)
    return out


def product_of(drawing, path=None):
    """The product model of a drawing (path or file name), or None when it is not listed."""
    if not drawing:
        return None
    hit = load(path).get(os.path.basename(str(drawing)).lower())
    return dict(hit) if hit else None
