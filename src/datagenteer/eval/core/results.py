"""
#results.py 

Defines the basic CheckResult class and Severity enumeration 
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class Severity(str, Enum):
    NONE     = "none"
    MINOR    = "minor"
    MODERATE = "moderate"
    SERIOUS  = "serious"
    MAX      = "max"


@dataclass
class CheckResult:
    failure_id: int
    criterion: str
    penalty: int
    severity: Severity
    detail: dict[str, Any] = field(default_factory=dict)

    def passed(self) -> bool:
        return self.penalty == 0

    def __str__(self) -> str:
        status = "PASS" if self.passed() else f"{self.severity.value.upper()} (penalty {self.penalty})"
        return f"[ID {self.failure_id}] {self.criterion}: {status}"
