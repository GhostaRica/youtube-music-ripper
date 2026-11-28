from dataclasses import dataclass
from typing import Any, Optional

@dataclass
class MenuItem:
    id: str
    label: str
    value: Optional[Any] = None
    action: Optional[callable] = None
    # Shown under the menu while this item is highlighted.
    description: Optional[str] = None
    # Headers group the items below them and can't be selected.
    is_header: bool = False

    @classmethod
    def header(cls, label: str) -> "MenuItem":
        return cls(id=f"header:{label}", label=label, is_header=True)
