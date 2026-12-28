"""Vercel entry point for the public StudyFlow demo."""

import os
import sys
from pathlib import Path

os.environ["STUDYFLOW_PUBLIC_DEMO"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parent / "StudyFlow"))

from StudyFlow.app import app
