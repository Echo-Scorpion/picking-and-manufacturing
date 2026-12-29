"""Compatibility entry point. Pass one directory containing input.json."""

from warehouse_sim.cli import packet_main


if __name__ == "__main__":
    raise SystemExit(packet_main())
