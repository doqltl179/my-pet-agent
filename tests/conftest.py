import os

import pytest
from PySide6.QtWidgets import QApplication

from my_pet_agent import call, settings

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(autouse=True)
def usual_names():
    QApplication.instance() or QApplication([])  # Without it no timer runs.
    yield
    call.answer_to(settings.NAMES)
