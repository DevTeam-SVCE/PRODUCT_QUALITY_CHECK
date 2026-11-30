#!/usr/bin/env python3
"""Measure any flat part from a top-down photo. Run with --help, or --list-steps."""
import sys

from partvision.cli import main

if __name__ == "__main__":
    import cv2
    cv2.setNumThreads(1)  # many small OpenCV calls: its thread pool costs more than it saves
    sys.exit(main())
