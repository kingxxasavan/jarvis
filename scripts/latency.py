"""Night-one check 6: ms from the end of his speech to Jarvis's first sound, over 10 requests.

Run on the PC from the repo folder: uv run python scripts/latency.py   (target: median <= 1500 ms)
"""
import sys

from jarvis_agent.__main__ import main

if __name__ == "__main__":
    raise SystemExit(main([*sys.argv[1:], "--latency", "10"]))
