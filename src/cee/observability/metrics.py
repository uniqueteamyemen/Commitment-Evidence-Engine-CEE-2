"""Minimal thread-safe Prometheus text metrics for the CEE API."""

from __future__ import annotations

from collections import defaultdict
from threading import Lock
from typing import Any


def _escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")


class MetricsRegistry:
    def __init__(self) -> None:
        self._lock = Lock()
        self._requests: dict[tuple[str, str, int], int] = defaultdict(int)
        self._durations: dict[tuple[str, str], float] = defaultdict(float)
        self._in_flight = 0
        self._errors = 0

    def request_started(self) -> None:
        with self._lock:
            self._in_flight += 1

    def request_finished(
        self,
        *,
        method: str,
        route: str,
        status_code: int,
        duration_seconds: float,
    ) -> None:
        with self._lock:
            self._in_flight = max(0, self._in_flight - 1)
            self._requests[(method, route, status_code)] += 1
            self._durations[(method, route)] += max(0.0, duration_seconds)
            if status_code >= 500:
                self._errors += 1

    def render(self) -> str:
        with self._lock:
            requests = dict(self._requests)
            durations = dict(self._durations)
            in_flight = self._in_flight
            errors = self._errors
        lines = [
            "# HELP cee_http_requests_total Total HTTP responses by method, route, and status.",
            "# TYPE cee_http_requests_total counter",
        ]
        for (method, route, status), count in sorted(requests.items()):
            lines.append(
                'cee_http_requests_total{method="%s",route="%s",status="%d"} %d'
                % (_escape(method), _escape(route), status, count)
            )
        lines.extend([
            "# HELP cee_http_request_duration_seconds_sum Cumulative request duration.",
            "# TYPE cee_http_request_duration_seconds_sum counter",
        ])
        for (method, route), total in sorted(durations.items()):
            lines.append(
                'cee_http_request_duration_seconds_sum{method="%s",route="%s"} %s'
                % (_escape(method), _escape(route), format(total, ".9f"))
            )
        lines.extend([
            "# HELP cee_http_requests_in_flight Current in-flight HTTP requests.",
            "# TYPE cee_http_requests_in_flight gauge",
            f"cee_http_requests_in_flight {in_flight}",
            "# HELP cee_http_errors_total Total HTTP responses with status >= 500.",
            "# TYPE cee_http_errors_total counter",
            f"cee_http_errors_total {errors}",
            "",
        ])
        return "\n".join(lines)


def get_metrics(app: Any) -> MetricsRegistry:
    registry = getattr(app.state, "metrics", None)
    if registry is None:
        registry = MetricsRegistry()
        app.state.metrics = registry
    return registry
