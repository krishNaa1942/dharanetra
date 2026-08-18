"""Minimal Prometheus-format metrics registry (no external client library).

Counters and gauges are thread-safe, label-less but route/status-tagged for
HTTP traffic. Render text exposition format for /api/metrics.
"""

import threading
from collections import defaultdict


class Registry:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._counters: dict[tuple[str, tuple[tuple[str, str], ...]], float] = defaultdict(float)
        self._gauges: dict[tuple[str, tuple[tuple[str, str], ...]], float] = defaultdict(float)
        self._counter_help: dict[str, str] = {}
        self._gauge_help: dict[str, str] = {}

    def counter(
        self,
        name: str,
        help_text: str,
        labels: dict[str, str] | None = None,
        amount: float = 1.0,
    ) -> None:
        with self._lock:
            self._counter_help.setdefault(name, help_text)
            self._counters[(name, _labels_tuple(labels))] += amount

    def gauge(self, name: str, help_text: str, value: float, labels: dict[str, str] | None = None) -> None:
        with self._lock:
            self._gauge_help.setdefault(name, help_text)
            self._gauges[(name, _labels_tuple(labels))] = value

    def render(self) -> str:
        with self._lock:
            lines = []
            for name, help_text in self._counter_help.items():
                lines.append(f"# HELP {name} {help_text}")
                lines.append(f"# TYPE {name} counter")
                for (metric_name, metric_labels), value in sorted(self._counters.items()):
                    if metric_name == name:
                        lines.append(f"{name}{_format_labels(metric_labels)} {value:.0f}")
            for name, help_text in self._gauge_help.items():
                lines.append(f"# HELP {name} {help_text}")
                lines.append(f"# TYPE {name} gauge")
                for (metric_name, metric_labels), value in sorted(self._gauges.items()):
                    if metric_name == name:
                        lines.append(f"{name}{_format_labels(metric_labels)} {value:.3f}")
            return "\n".join(lines) + "\n"


def _labels_tuple(labels: dict[str, str] | None) -> tuple[tuple[str, str], ...]:
    return tuple(sorted((labels or {}).items()))


def _format_labels(labels: tuple[tuple[str, str], ...]) -> str:
    if not labels:
        return ""
    inner = ",".join(f'{key}="{value}"' for key, value in labels)
    return "{" + inner + "}"


registry = Registry()