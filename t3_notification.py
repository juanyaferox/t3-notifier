#!/usr/bin/env python3
from pathlib import Path
import sys

from t3_notifier.runner import main

if __name__ == "__main__":
    config_path = str(Path(__file__).resolve().parent / "config.json")
    main(sys.argv[1:], config_path)
