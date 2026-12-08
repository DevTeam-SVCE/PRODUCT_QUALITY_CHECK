"""Convert STEP solids to a cached, visible-edge 2D DXF using Open CASCADE.

Open CASCADE is imported only when a STEP conversion is requested. The generated DXF
is an internal projection, not a feature-semantic drawing of the original 3D model.
"""
from dataclasses import dataclass
import hashlib
import json
import math
import os
from pathlib import Path
import sys
import tempfile

import numpy as np


CACHE_FORMAT_VERSION = 2  # 2: seam (RgN) lines no longer projected


class StepConversionError(SystemExit):
    """A STEP import, projection, or generated-DXF validation failure."""


@dataclass(frozen=True)
class ConversionResult:
    dxf_path: str
    cache_key: str
    cache_hit: bool
    source_length_units: tuple[str, ...]
    view_direction: tuple[float, float, float]
    view_up: tuple[float, float, float]
    projected_edge_count: int


def _load_ocp():
    try:
        from OCP.BRepAdaptor import BRepAdaptor_Curve
        from OCP.GCPnts import GCPnts_QuasiUniformDeflection
        from OCP.GeomAbs import GeomAbs_Circle, GeomAbs_Line
        from OCP.HLRAlgo import HLRAlgo_Projector
        from OCP.HLRBRep import HLRBRep_Algo, HLRBRep_HLRToShape
        from OCP.IFSelect import IFSelect_RetDone
        from OCP.STEPControl import STEPControl_Reader
        from OCP.TopAbs import TopAbs_EDGE
        from OCP.TopExp import TopExp_Explorer
        from OCP.TopoDS import TopoDS
        try:  # cadquery-ocp 8.x
            from OCP.collections import Sequence_TCollection_AsciiString
        except ImportError:  # cadquery-ocp 7.x (the newest available for Python < 3.11)
            from OCP.TColStd import TColStd_SequenceOfAsciiString as Sequence_TCollection_AsciiString
        from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt
    except (ImportError, OSError) as exc:
        raise StepConversionError(
            "STEP input requires the optional Open CASCADE package. Install it with "
            "'python -m pip install -r requirements-step.txt'."
        ) from exc

    return {
        "BRepAdaptor_Curve": BRepAdaptor_Curve,
        "GCPnts_QuasiUniformDeflection": GCPnts_QuasiUniformDeflection,
        "GeomAbs_Circle": GeomAbs_Circle,
        "GeomAbs_Line": GeomAbs_Line,
        "HLRAlgo_Projector": HLRAlgo_Projector,
        "HLRBRep_Algo": HLRBRep_Algo,
        "HLRBRep_HLRToShape": HLRBRep_HLRToShape,
        "IFSelect_RetDone": IFSelect_RetDone,
        "STEPControl_Reader": STEPControl_Reader,
        "TopAbs_EDGE": TopAbs_EDGE,
        "TopExp_Explorer": TopExp_Explorer,
        "TopoDS": TopoDS,
        "Sequence_TCollection_AsciiString": Sequence_TCollection_AsciiString,
        "gp_Ax2": gp_Ax2,
        "gp_Dir": gp_Dir,
        "gp_Pnt": gp_Pnt,
    }


def _vector(value, name):
    try:
        v = np.asarray(value, dtype=float)
    except (TypeError, ValueError) as exc:
        raise StepConversionError(f"STEP projection {name} must be a finite 3D vector.") from exc
    if v.shape != (3,) or not np.isfinite(v).all():
        raise StepConversionError(f"STEP projection {name} must be a finite 3D vector.")
    length = float(np.linalg.norm(v))
    if length <= 1e-12:
        raise StepConversionError(f"STEP projection {name} cannot be the zero vector.")
    return v / length


def _projection_basis(direction, up):
    direction = _vector(direction, "direction")
    up = _vector(up, "up")
    projected_up = up - np.dot(up, direction) * direction
    up_length = float(np.linalg.norm(projected_up))
    if up_length <= 1e-8:
        raise StepConversionError("STEP projection up vector must not be parallel to its direction vector.")
    projected_up /= up_length
    right = np.cross(projected_up, direction)
    right /= np.linalg.norm(right)
    return tuple(direction), tuple(right)


def _default_cache_dir():
    if os.name == "nt":
        root = os.environ.get("LOCALAPPDATA")
        if root:
            return Path(root) / "PartVision" / "cache" / "step_to_dxf"
        return Path.home() / "AppData" / "Local" / "PartVision" / "cache" / "step_to_dxf"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Caches" / "PartVision" / "step_to_dxf"
    root = os.environ.get("XDG_CACHE_HOME")
    return Path(root) / "PartVision" / "step_to_dxf" if root else Path.home() / ".cache" / "PartVision" / "step_to_dxf"


def _file_sha256(path):
    digest = hashlib.sha256()
    try:
        with open(path, "rb") as f:
            for block in iter(lambda: f.read(1024 * 1024), b""):
                digest.update(block)
    except OSError as exc:
        raise StepConversionError(f"Cannot read STEP file '{path}': {exc}") from exc
    return digest.hexdigest()


def _cache_key(source_hash, direction, up, deflection_mm):
    settings = {
        "format_version": CACHE_FORMAT_VERSION,
        "source_sha256": source_hash,
        "projection": {
            "direction": [float(f"{v:.12g}") for v in direction],
            "up": [float(f"{v:.12g}") for v in up],
        },
        "linear_deflection_mm": float(f"{deflection_mm:.12g}"),
        "units": "mm",
        "hidden_edges": False,
    }
    return hashlib.sha256(json.dumps(settings, sort_keys=True, separators=(",", ":")).encode("ascii")).hexdigest()


def _read_step_and_project(step_path, direction, right, ocp):
    reader = ocp["STEPControl_Reader"]()
    try:
        status = reader.ReadFile(os.fspath(step_path))
    except Exception as exc:
        raise StepConversionError(f"Could not read STEP file '{step_path}': {exc}") from exc
    if status != ocp["IFSelect_RetDone"]:
        raise StepConversionError(f"Could not read STEP file '{step_path}': OCCT rejected the STEP file.")

    units, angles, solid_angles = (ocp["Sequence_TCollection_AsciiString"]() for _ in range(3))
    try:
        reader.FileUnits(units, angles, solid_angles)
        source_units = tuple(sorted({units.Value(i).ToCString().strip() for i in range(1, units.Length() + 1)}))
    except Exception as exc:
        raise StepConversionError(f"Could not determine the length units declared by STEP file '{step_path}': {exc}") from exc
    if not source_units or any(not name or name.lower() in {"unknown", "unspecified", "unitless"} for name in source_units):
        raise StepConversionError(
            f"STEP file '{step_path}' does not declare a usable length unit; refusing to assume a unit."
        )

    try:
        reader.SetSystemLengthUnit(1.0)
        transferred = reader.TransferRoots()
        shape = reader.OneShape()
    except Exception as exc:
        raise StepConversionError(f"Could not import STEP geometry from '{step_path}': {exc}") from exc
    if transferred <= 0 or shape.IsNull():
        raise StepConversionError(f"STEP file '{step_path}' contains no geometry that OCCT could transfer.")

    try:
        algo = ocp["HLRBRep_Algo"]()
        algo.Add(shape)
        camera = ocp["gp_Ax2"](
            ocp["gp_Pnt"](0.0, 0.0, 0.0),
            ocp["gp_Dir"](*direction),
            ocp["gp_Dir"](*right),
        )
        algo.Projector(ocp["HLRAlgo_Projector"](camera))
        algo.Update()
        algo.Hide()
        extractor = ocp["HLRBRep_HLRToShape"](algo)
        # Sharp edges, smooth (tangent) edges and silhouettes. RgN lines (seam edges of closed surfaces, e.g. the
        # seam of a countersink cone) are left out, as on any technical drawing: projected along the axis they are
        # short radial lines that cut a hole's chamfer ring into two half-moon regions (phantom features).
        visible = (
            extractor.VCompound(),
            extractor.Rg1LineVCompound(),
            extractor.OutLineVCompound(),
        )
    except Exception as exc:
        raise StepConversionError(f"Could not project STEP geometry from '{step_path}': {exc}") from exc
    return visible, source_units


def _point_xy(point, tolerance):
    x, y, z = float(point.X()), float(point.Y()), float(point.Z())
    if not all(math.isfinite(v) for v in (x, y, z)):
        raise StepConversionError("OCCT produced a non-finite projected coordinate.")
    if abs(z) > max(1e-7, tolerance * 1e-3):
        raise StepConversionError("OCCT produced an edge outside the requested orthographic projection plane.")
    return x, y


def _write_dxf(path, visible, ocp, deflection_mm):
    import ezdxf

    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 4
    msp = doc.modelspace()
    edge_count = 0
    circle_epsilon = max(1e-7, deflection_mm * 1e-3)

    for compound in visible:
        explorer = ocp["TopExp_Explorer"](compound, ocp["TopAbs_EDGE"])
        while explorer.More():
            edge = ocp["TopoDS"].Edge(explorer.Current())
            try:
                curve = ocp["BRepAdaptor_Curve"](edge)
                first, last = float(curve.FirstParameter()), float(curve.LastParameter())
                start = _point_xy(curve.Value(first), deflection_mm)
                end = _point_xy(curve.Value(last), deflection_mm)
                curve_type = curve.GetType()
                if curve_type == ocp["GeomAbs_Line"]:
                    if math.dist(start, end) > 1e-12:
                        msp.add_line(start, end, dxfattribs={"layer": "VISIBLE"})
                        edge_count += 1
                elif curve_type == ocp["GeomAbs_Circle"] and abs(last - first) >= 2 * math.pi - 1e-7 \
                        and math.dist(start, end) <= circle_epsilon:
                    circle = curve.Circle()
                    center = _point_xy(circle.Location(), deflection_mm)
                    radius = float(circle.Radius())
                    if not math.isfinite(radius) or radius <= 0:
                        raise StepConversionError("OCCT produced an invalid projected circle.")
                    msp.add_circle(center, radius, dxfattribs={"layer": "VISIBLE"})
                    edge_count += 1
                else:
                    sampled = ocp["GCPnts_QuasiUniformDeflection"](curve, deflection_mm)
                    if not sampled.IsDone() or sampled.NbPoints() < 2:
                        raise StepConversionError("OCCT could not discretize a projected STEP edge.")
                    points = [
                        _point_xy(sampled.Value(i), deflection_mm)
                        for i in range(1, sampled.NbPoints() + 1)
                    ]
                    cleaned = [points[0]]
                    cleaned.extend(p for p in points[1:] if math.dist(p, cleaned[-1]) > 1e-12)
                    if len(cleaned) >= 2:
                        msp.add_lwpolyline(cleaned, dxfattribs={"layer": "VISIBLE"})
                        edge_count += 1
            except StepConversionError:
                raise
            except Exception as exc:
                raise StepConversionError(f"Could not encode a projected STEP edge as DXF: {exc}") from exc
            explorer.Next()

    if edge_count == 0:
        raise StepConversionError("STEP projection produced no visible edges.")
    try:
        doc.saveas(path)
    except Exception as exc:
        raise StepConversionError(f"Could not write generated DXF '{path}': {exc}") from exc
    _validate_dxf(path)
    return edge_count


def _validate_dxf(path):
    import ezdxf

    try:
        doc = ezdxf.readfile(path)
        if int(doc.header.get("$INSUNITS", 0)) != 4:
            raise StepConversionError("Generated DXF does not declare millimetres in $INSUNITS.")
        entities = list(doc.modelspace())
    except StepConversionError:
        raise
    except Exception as exc:
        raise StepConversionError(f"Generated DXF failed validation: {exc}") from exc
    if not entities:
        raise StepConversionError("Generated DXF contains no projected geometry.")
    supported = {"LINE", "CIRCLE", "LWPOLYLINE"}
    if not any(entity.dxftype() in supported for entity in entities):
        raise StepConversionError("Generated DXF contains no supported 2D projected geometry.")
    bounds = []
    for entity in entities:
        kind = entity.dxftype()
        if kind == "LINE":
            bounds.extend((entity.dxf.start.x, entity.dxf.start.y, entity.dxf.end.x, entity.dxf.end.y))
        elif kind == "CIRCLE":
            center, radius = entity.dxf.center, entity.dxf.radius
            bounds.extend((center.x - radius, center.x + radius, center.y - radius, center.y + radius))
        elif kind == "LWPOLYLINE":
            bounds.extend(coord for point in entity.get_points("xy") for coord in point)
    if not bounds or not all(math.isfinite(float(value)) for value in bounds):
        raise StepConversionError("Generated DXF contains invalid projected coordinates.")


def _read_cache_metadata(path, key):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        units = tuple(data["source_length_units"])
        edge_count = int(data["projected_edge_count"])
        if data.get("cache_key") != key or not units or edge_count <= 0:
            return None
    except (OSError, ValueError, TypeError, KeyError):
        return None
    return units, edge_count


def _write_cache_metadata(path, key, source_units, edge_count):
    data = {
        "cache_key": key,
        "source_length_units": list(source_units),
        "projected_edge_count": edge_count,
    }
    fd, temporary_path = tempfile.mkstemp(prefix=f".{key}.", suffix=".tmp.json", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, sort_keys=True)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temporary_path, path)
    except OSError as exc:
        raise StepConversionError(f"Could not write STEP cache metadata '{path}': {exc}") from exc
    finally:
        if os.path.exists(temporary_path):
            try:
                os.unlink(temporary_path)
            except OSError as exc:
                raise StepConversionError(f"Could not remove temporary STEP cache metadata '{temporary_path}': {exc}") from exc


def convert_step_to_dxf(
    step_path,
    *,
    view_direction=(0.0, 0.0, 1.0),
    view_up=(0.0, 1.0, 0.0),
    deflection_mm=0.01,
    cache_dir=None,
):
    """Import a STEP model, project its visible edges, and return a validated cached DXF."""
    step_path = os.path.abspath(os.fspath(step_path))
    if not os.path.isfile(step_path):
        raise StepConversionError(f"STEP file does not exist: '{step_path}'.")
    direction, right = _projection_basis(view_direction, view_up)
    up = tuple(_vector(view_up, "up"))
    try:
        deflection_mm = float(deflection_mm)
    except (TypeError, ValueError) as exc:
        raise StepConversionError("STEP projection deflection must be a positive finite number in millimetres.") from exc
    if not math.isfinite(deflection_mm) or deflection_mm <= 0:
        raise StepConversionError("STEP projection deflection must be a positive finite number in millimetres.")

    source_hash = _file_sha256(step_path)
    key = _cache_key(source_hash, direction, up, deflection_mm)
    output_dir = Path(cache_dir) if cache_dir is not None else _default_cache_dir()
    output_path = output_dir / f"{key}.dxf"
    metadata_path = output_dir / f"{key}.json"
    try:
        output_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise StepConversionError(f"Cannot create STEP conversion cache '{output_dir}': {exc}") from exc

    if output_path.is_file():
        try:
            _validate_dxf(output_path)
            cache_metadata = _read_cache_metadata(metadata_path, key)
            if cache_metadata is None:
                raise StepConversionError("STEP cache metadata is missing or invalid.")
        except StepConversionError:
            for invalid_path in (output_path, metadata_path):
                if invalid_path.exists():
                    try:
                        invalid_path.unlink()
                    except OSError as exc:
                        raise StepConversionError(f"Cannot remove invalid STEP cache file '{invalid_path}': {exc}") from exc
        else:
            return ConversionResult(
                dxf_path=str(output_path),
                cache_key=key,
                cache_hit=True,
                source_length_units=cache_metadata[0],
                view_direction=direction,
                view_up=up,
                projected_edge_count=cache_metadata[1],
            )

    ocp = _load_ocp()
    temporary_path = None
    try:
        visible, source_units = _read_step_and_project(step_path, direction, right, ocp)
        fd, temporary_path = tempfile.mkstemp(prefix=f".{key}.", suffix=".tmp.dxf", dir=output_dir)
        os.close(fd)
        edge_count = _write_dxf(temporary_path, visible, ocp, deflection_mm)
        if _file_sha256(step_path) != source_hash:
            raise StepConversionError(f"STEP file '{step_path}' changed during conversion; retry the conversion.")
        _write_cache_metadata(metadata_path, key, source_units, edge_count)
        os.replace(temporary_path, output_path)
        temporary_path = None
    except StepConversionError:
        raise
    except OSError as exc:
        raise StepConversionError(f"Could not publish STEP conversion to cache '{output_path}': {exc}") from exc
    finally:
        if temporary_path and os.path.exists(temporary_path):
            try:
                os.unlink(temporary_path)
            except OSError as exc:
                raise StepConversionError(
                    f"Could not remove temporary STEP conversion '{temporary_path}': {exc}"
                ) from exc

    return ConversionResult(
        dxf_path=str(output_path),
        cache_key=key,
        cache_hit=False,
        source_length_units=source_units,
        view_direction=direction,
        view_up=up,
        projected_edge_count=edge_count,
    )
