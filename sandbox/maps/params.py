"""Param schema and validation. Values are JSON: numbers, bools, ISO dates
as strings, a bbox as [south, west, north, east], strings as a list."""

from dataclasses import asdict, dataclass
from datetime import date
from inspect import cleandoc

TYPES = ("float", "int", "bool", "date", "bbox", "strings")


@dataclass(frozen=True)
class Param:
    name: str
    type: str
    default: object
    min: float | None = None
    max: float | None = None
    unit: str = ""
    ground: bool = False  # a length on the ground, not multiplied by view.zoom
    help: str = ""
    # Long help: "# " heading lines, blank-line paragraphs, "- " bullets.
    doc: str = ""

    @property
    def zooms(self) -> bool:
        """A drawing length: the runner multiplies it by view.zoom."""
        return self.unit in ("m", "m/px") and not self.ground

    def schema(self) -> dict:
        return asdict(self) | {"doc": cleandoc(self.doc), "zooms": self.zooms}


def number(p: Param, value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ValueError(f"{p.name}: {value!r} is not a number")
    if p.min is not None and value < p.min:
        raise ValueError(f"{p.name}: {value} < min {p.min}")
    if p.max is not None and value > p.max:
        raise ValueError(f"{p.name}: {value} > max {p.max}")
    return value


def validate(p: Param, value: object) -> object:
    """The value as the stage takes it (a date for `date`), or ValueError."""
    match p.type:
        case "float":
            return float(number(p, value))
        case "int":
            if not isinstance(value, int) or isinstance(value, bool):
                raise ValueError(f"{p.name}: {value!r} is not an int")
            return int(number(p, value))
        case "bool":
            if not isinstance(value, bool):
                raise ValueError(f"{p.name}: {value!r} is not a bool")
            return value
        case "date":
            if not isinstance(value, str):
                raise ValueError(f"{p.name}: {value!r} is not a date string")
            return date.fromisoformat(value)
        case "bbox":
            if not isinstance(value, list) or len(value) != 4:
                raise ValueError(f"{p.name}: {value!r} is not [s, w, n, e]")
            s, w, n, e = (float(number(p, v)) for v in value)
            if not (s < n and w < e):
                raise ValueError(f"{p.name}: needs south < north and west < east")
            return s, w, n, e
        case "strings":
            if not isinstance(value, list | tuple) or not all(
                isinstance(v, str) for v in value
            ):
                raise ValueError(f"{p.name}: {value!r} is not a list of strings")
            return tuple(value)
    raise ValueError(f"{p.name}: unknown type {p.type}")


def resolve(
    params: tuple[Param, ...], values: dict, zoom: float = 1.0
) -> dict[str, object]:
    """Every param's validated value, the default where values has none;
    drawing lengths multiplied by zoom after validation."""
    unknown = set(values) - {p.name for p in params}
    if unknown:
        raise ValueError(f"unknown params {sorted(unknown)}")
    out = {p.name: validate(p, values.get(p.name, p.default)) for p in params}
    if zoom == 1:
        return out
    return {p.name: out[p.name] * zoom if p.zooms else out[p.name] for p in params}
