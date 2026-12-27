"""Load optional backend settings before launching a local API or worker."""
import os
import sys
from pathlib import Path
from dotenv import load_dotenv

root=Path(__file__).resolve().parents[1]
load_dotenv(root/'.env',override=False)
if len(sys.argv)<2: raise SystemExit('Provide a program to launch')
os.execvpe(sys.argv[1],sys.argv[1:],os.environ)
