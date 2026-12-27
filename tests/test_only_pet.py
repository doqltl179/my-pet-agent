"""Starting the pet while another one is on, each in its own process as in real use."""

import os
import subprocess
import sys
import uuid

import pytest

START = """
import sys
from PySide6.QtCore import QObject
from my_pet_agent import app

class Pet(QObject):
    def start(self): print("on", flush=True)
    def close(self): pass

app.Pet = Pet
app.ONLY_PET, app.CLOSING_MS = sys.argv[1], int(sys.argv[2])
sys.exit(app.run())
"""


@pytest.fixture
def start():
    """Start a pet. The name keeps it apart from a pet that is on while the tests run."""
    pets, name = [], uuid.uuid4().hex

    def start(wait_ms):
        command = [sys.executable, "-c", START, name, str(wait_ms)]
        pipes = {"stdout": subprocess.PIPE, "stderr": subprocess.PIPE}
        environment = os.environ | {"PYTHONUTF8": "1"}
        pets.append(subprocess.Popen(command, **pipes, env=environment, encoding="utf-8"))
        return pets[-1]

    yield start
    for pet in pets:
        pet.kill()
        pet.communicate()


def test_only_one_pet_is_on_until_it_is_gone(start):
    first = start(0)
    assert first.stdout.readline() == "on\n"

    second, waiting = start(0), start(60_000)
    assert second.stdout.readline() == ""
    assert "이미 켜져 있어서" in second.stderr.read()
    assert second.wait(10) == 1
    assert waiting.poll() is None

    first.kill()  # It had no chance to say that it ends.
    assert waiting.stdout.readline() == "on\n"
