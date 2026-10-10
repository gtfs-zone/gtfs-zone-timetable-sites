"""Map variants: render(prepared feed, params) -> {map name: HTML fragment}."""

from collections.abc import Callable

from sandbox.maps.feeds import Prepared
from sandbox.maps.variants import current

type Variant = Callable[[Prepared, dict[str, str]], dict[str, str]]

VARIANTS: dict[str, Variant] = {
    "current": current.render,
}
