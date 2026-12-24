"""W21-FLOW: the mistakes of the pipeline as pairs (the right case passes, the wrong one is caught) and what must hold whatever the hidden variables are:
clock and file times, letter case, order of mods and plugins, a cut at any step, free memory, a held lock, a late archive, a second run."""
import contextlib, io, json, os, random, re, shutil, unittest
from pathlib import Path
from unittest import mock
from _helpers import group, plugin_bytes, record, sub, z
from fixture import FakeMO2, modops, put
import modops_autodebug as autodebug, modops_fastpath as fastpath, modops_hostlock as hostlock, modops_newgame, modops_rules as rules, modops_stability as stability
import test_smoke_tune as smoke, test_w20_go as w20
FOREIGN = ("Größe".encode("cp1252") + b" ", "設定".encode("cp950"), b"\x81\xff")
