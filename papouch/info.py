import re
from dataclasses import dataclass
from typing import Optional


@dataclass
class QuidoInfo:
    """Model name, I/O counts, and version reported by a Quido device."""

    outputs: int
    inputs: int
    name: str
    version: Optional[str] = None
    raw: Optional[str] = None

    @classmethod
    def from_raw_name_and_version(cls, raw: str) -> "QuidoInfo":
        """Parse and retain the original text payload of the device's `?` reply."""
        name, *fields = (field.strip() for field in raw.split(";"))
        counts = re.search(r"\b([0-9]+)/([0-9]+)[A-Za-z]*\b", name)
        if counts is None:
            raise ValueError(f"Missing input/output counts in Quido name: {name!r}")
        version = next((field for field in fields if re.match(r"v[0-9]", field)), None)
        return cls(inputs=int(counts[1]), outputs=int(counts[2]), version=version,
                   name=name, raw=raw)
