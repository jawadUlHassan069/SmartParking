"""
Root conftest.py

Adds backend/ to sys.path so that test_api.py (which imports 'main' and
'na_engine' without the 'backend.' prefix) can find those modules when pytest
is run from the project root (SmartParking/).
"""
import sys
import os

# Insert backend/ at the front of the module search path.
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "backend"))




