from __future__ import annotations

import unittest

from cee.observability.metrics import MetricsRegistry


class MetricsRegistryTests(unittest.TestCase):
    def test_metrics_render_requests_duration_errors_and_inflight(self):
        metrics = MetricsRegistry()
        metrics.request_started()
        self.assertIn("cee_http_requests_in_flight 1", metrics.render())
        metrics.request_finished(
            method="POST",
            route="/cases/{case_id}/evidence",
            status_code=201,
            duration_seconds=0.25,
        )
        metrics.request_started()
        metrics.request_finished(
            method="GET",
            route="/cases",
            status_code=500,
            duration_seconds=0.5,
        )

        text = metrics.render()
        self.assertIn(
            'cee_http_requests_total{method="POST",route="/cases/{case_id}/evidence",status="201"} 1',
            text,
        )
        self.assertIn(
            'cee_http_requests_total{method="GET",route="/cases",status="500"} 1',
            text,
        )
        self.assertIn(
            'cee_http_request_duration_seconds_sum{method="POST",route="/cases/{case_id}/evidence"} 0.250000000',
            text,
        )
        self.assertIn("cee_http_requests_in_flight 0", text)
        self.assertIn("cee_http_errors_total 1", text)


if __name__ == "__main__":
    unittest.main()
