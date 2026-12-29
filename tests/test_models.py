import hashlib
import io
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import huggingface_hub
import pytest
from huggingface_hub.errors import LocalEntryNotFoundError

from my_pet_agent import models


@pytest.fixture
def hub(monkeypatch):
    """A model of two files, one of them already on this PC, that arrives in four pieces."""
    monkeypatch.setattr(models, "REPORT_SECONDS", 0)

    def snapshot_download(repo, *, tqdm_class=None, dry_run=False, local_files_only=False, **_):
        if local_files_only:
            raise LocalEntryNotFoundError("missing")
        if dry_run:
            return [SimpleNamespace(file_size=size, will_download=size == 400) for size in (400, 7)]
        network, disk = (tqdm_class(total=0, unit="B") for _ in range(2))
        files = tqdm_class(total=2)
        for _ in range(4):
            network.update(90)  # Compressed, so it never reaches the size of the file.
            disk.update(100)
            files.update(1)
        network.update(40)  # Late news about something already reported.
        return "folder"

    monkeypatch.setattr(huggingface_hub, "snapshot_download", snapshot_download)


def test_a_download_reports_its_progress(hub):
    reports = []
    folder = models.fetch(("someone/model", "abc"), None, lambda *report: reports.append(report))
    assert folder.name == "folder"
    assert {total for _, total in reports} == {400}
    assert [done for done, _ in reports] == [90, 100, 180, 200, 270, 300, 360, 400]


def test_a_model_on_this_pc_is_not_downloaded_again(monkeypatch):
    monkeypatch.setattr(huggingface_hub, "snapshot_download", lambda *_, local_files_only, **__: "here")
    assert models.fetch(("someone/model", "abc"), None, pytest.fail).name == "here"


def test_two_that_need_the_speech_detector_at_once_download_it_once(monkeypatch, tmp_path):
    asked = []

    def urlopen(url, timeout):
        asked.append(url)
        time.sleep(0.05)  # Long enough for the other one to come and look.
        return io.BytesIO(b"model")

    monkeypatch.setattr(models, "HOME", tmp_path / "home")
    monkeypatch.setattr(models, "SPEECH_DETECTOR_SHA256", hashlib.sha256(b"model").hexdigest())
    monkeypatch.setattr(models.urllib.request, "urlopen", urlopen)
    with ThreadPoolExecutor(2) as threads:
        paths = [
            thread.result() for thread in [threads.submit(models.fetch_speech_detector) for _ in range(2)]
        ]
    assert [path.read_bytes() for path in paths] == [b"model"] * 2 and len(asked) == 1


def test_amounts_have_a_fitting_unit():
    assert models.amount(1.25e9, 2.52e9) == "2.5GB 중 1.2GB"
    assert models.amount(40e6, 81e6) == "81.0MB 중 40.0MB"
