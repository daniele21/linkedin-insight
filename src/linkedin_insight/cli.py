"""Foundation CLI: only offline diagnostics and synthetic demo."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json

from .config import Settings
from .domain.fakes import FakeProvider, FakeSink
from .domain.models import Aggregation, Capture, OutboxItem, Window


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Authorized analytics collector (offline foundation)")
    parser.add_argument("command", choices=["doctor", "demo"])
    args = parser.parse_args(argv)
    try:
        settings = Settings.from_env()
    except ValueError:
        # Validation errors can contain input values. Never echo them.
        print("Configuration rejected; live access and persistence are disabled.")
        return 2
    if args.command == "doctor":
        print(json.dumps({"mode": "offline", "live": settings.live, "persist": settings.persist,
                          "sink_write": settings.sink_write, "demographics": "NOT_DOCUMENTED"}))
        return 0
    provider, sink = FakeProvider(), FakeSink()
    capture = Capture(run_id="synthetic-run", captured_at=datetime.now(timezone.utc))
    window = Window(aggregation=Aggregation.LIFETIME)
    metrics = provider.fetch_metrics(provider.account_id, provider.post,
                                     ["IMPRESSION", "REACTION", "MEMBERS_REACHED"], window, capture)
    items = [OutboxItem(key=o.observation_id, observation=o) for o in metrics]
    sink.upsert(items)
    sink.upsert(items)
    print(json.dumps({"mode": "synthetic", "observations": len(sink.rows),
                      "metrics": [{"metric": o.metric, "value": o.value,
                                   "status": o.availability.value} for o in metrics]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
