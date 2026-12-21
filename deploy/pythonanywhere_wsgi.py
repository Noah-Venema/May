# Paste the contents of this file into your PythonAnywhere WSGI file
# (Web tab -> "WSGI configuration file"), replacing YOURUSERNAME.
import os
import sys

path = "/home/YOURUSERNAME/May"
if path not in sys.path:
    sys.path.insert(0, path)

os.environ["SESSION_COOKIE_SECURE"] = "1"  # site is served over https

from app import app as application  # noqa: E402
