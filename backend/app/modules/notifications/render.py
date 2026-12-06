"""Template rendering: ``{var}`` placeholders, nothing else (no attribute access or format
specs, so gym-edited templates can't reach into objects). Unknown variables stay visible."""

import re
from collections.abc import Mapping

_VAR = re.compile(r"\{([a-z_]{1,40})\}")


def render(template: str, variables: Mapping[str, object]) -> str:
    def sub(m: re.Match[str]) -> str:
        value = variables.get(m.group(1))
        return m.group(0) if value is None else str(value)

    return _VAR.sub(sub, template)


def unknown_variables(template: str, allowed: tuple[str, ...]) -> list[str]:
    return sorted({v for v in _VAR.findall(template) if v not in allowed})
