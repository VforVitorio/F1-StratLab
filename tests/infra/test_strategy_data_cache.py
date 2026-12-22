"""Exercise the shared cache with a small snapshot in the Hub's directory layout."""

from __future__ import annotations

from pathlib import Path

import huggingface_hub
import pytest
from huggingface_hub.utils import filter_repo_objects

from src.f1_strat_manager import data_cache


@pytest.mark.parametrize("checkout", [True, False])
@pytest.mark.parametrize("override", [None, "relative", "absolute"])
def test_data_root_is_canonical(tmp_path, monkeypatch, checkout, override):
    package = tmp_path / "package"
    package.mkdir()
    (package / ".git").touch()  # A Git worktree uses a file.
    source = package if checkout else package / ".venv" / "Lib" / "site-packages"
    monkeypatch.setattr(data_cache, "__file__", str(source / "src" / "data_cache.py"))
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("F1_STRAT_DATA_ROOT", raising=False)
    expected = package / "data" if checkout else tmp_path / "home" / ".f1-strat" / "data"
    if override:
        expected = tmp_path / "custom" / "assets"
        value = str(expected) if override == "absolute" else "custom/../custom/assets"
        monkeypatch.setenv("F1_STRAT_DATA_ROOT", value)

    assert data_cache.get_data_root() == expected
    assert expected.is_dir()


def test_local_race_prepares_shared_assets_only(tmp_path, monkeypatch):
    from scripts.cli import runner

    root = tmp_path / "assets"
    race = root / "raw/2025/Local"
    race.mkdir(parents=True)
    (race / "laps.parquet").touch()
    monkeypatch.setenv("F1_STRAT_DATA_ROOT", str(root))
    monkeypatch.delenv("F1_STRAT_OFFLINE", raising=False)
    monkeypatch.delenv("F1_STRAT_NO_FIRST_RUN", raising=False)
    monkeypatch.setattr(runner, "pick_race", lambda races: races[0])

    def download(patterns, **kwargs):
        assert not any(pattern.startswith("data/raw/") for pattern in patterns)
        for path in data_cache._missing_strategy_assets(root, 2025):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()

    monkeypatch.setattr(data_cache, "_snapshot_download", download)
    assert runner._pick_prepared_race(["Local"]) == race
    assert (root / "processed/laps_featured_2025.parquet").is_file()


def test_selected_strategy_race_prepares_and_reuses_custom_cache(tmp_path, monkeypatch):
    data_root = tmp_path / "strategy-assets"
    monkeypatch.setenv("F1_STRAT_DATA_ROOT", str(data_root))
    monkeypatch.delenv("F1_STRAT_OFFLINE", raising=False)
    monkeypatch.delenv("F1_STRAT_NO_FIRST_RUN", raising=False)
    race_folder = "data/raw/2025/Miami_Gardens"
    artifacts = (
        *(f"data/models/{name}" for name in data_cache._CRITICAL_MODEL_FILES),
        "data/processed/laps_featured_2025.parquet",
        *(f"data/{name}" for name in data_cache._STRATEGY_SUPPORT_FILES),
        "data/processed/radio_nlp/intent_labeled_data.csv",
        f"{race_folder}/metadata.json",
        f"{race_folder}/laps.parquet",
        "data/raw/2025/Melbourne/laps.parquet",
        "data/raw/radio_audio/2025/united_states_miami/1.mp3",
    )
    transfers: list[list[str]] = []

    def download(*, local_dir, allow_patterns, ignore_patterns, **kwargs):
        selected = list(
            filter_repo_objects(
                artifacts, allow_patterns=allow_patterns, ignore_patterns=ignore_patterns
            )
        )
        transfers.append(selected)
        for artifact in selected:
            target = Path(local_dir) / artifact
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(artifact, encoding="utf-8")

    monkeypatch.setattr(huggingface_hub, "snapshot_download", download)
    race_dir = data_cache.ensure_strategy_data(2025, "Miami", show_progress=False)

    assert race_dir == data_root / "raw" / "2025" / "Miami_Gardens"
    assert transfers == [list(artifacts[:-2])]
    for artifact in artifacts[:-2]:
        path = data_root / artifact.removeprefix("data/")
        assert path.read_text(encoding="utf-8") == artifact
    assert not (tmp_path / "data").exists()
    assert not (data_root / "data").exists()
    assert not (data_root / "raw" / "2025" / "Melbourne").exists()
    assert not (data_root / "raw" / "radio_audio").exists()

    for missing in (
        "processed/laps_featured_2025.parquet",
        "models/nlp/intent_setfit_modernbert_v1/model.safetensors",
        "models/nlp/ner_v1/bert_bio_v1/bert_bio_state_dict.pt",
    ):
        target = data_root / missing
        target.unlink()
        assert data_cache.ensure_strategy_data(2025, "Miami", show_progress=False) == race_dir
        assert target.is_file()
        assert transfers[-1] == [f"data/{missing}"]

    def unexpected_download(**kwargs):
        pytest.fail("A prepared race must be usable without contacting the Hub")

    monkeypatch.setattr(huggingface_hub, "snapshot_download", unexpected_download)
    assert data_cache.ensure_strategy_data(2025, "Miami_Gardens") == race_dir


@pytest.mark.parametrize(
    "missing",
    [
        "models/lap_time/xgb_laptime_delta_feature_names.json",
        "models/lap_time/xgb_laptime_delta_final.json",
        "models/pit_prediction/model_config.json",
        "models/pit_prediction/model_config_undercut_v1.json",
        "models/pit_prediction/hist_pit_p95_v1.pkl",
        "models/pit_prediction/calibrator_undercut_v1.pkl",
        "models/overtake_probability/model_config.json",
        "models/safety_car_probability/feature_list_v1.json",
        "models/tire_degradation/routing_config.json",
        "models/tire_degradation/encoding_maps.json",
        "models/tire_degradation/tiredeg_C3_ft.pt",
        "models/nlp/intent_setfit_modernbert_v1/modules.json",
        "models/nlp/ner_v1/bert_bio_v1/tokenizer.json",
        "processed/circuit_clustering/circuit_clusters_k4.parquet",
    ],
)
def test_repairs_missing_assets_needed_at_load_time(tmp_path, monkeypatch, missing):
    data_root = tmp_path / "strategy-assets"
    monkeypatch.setenv("F1_STRAT_DATA_ROOT", str(data_root))
    monkeypatch.delenv("F1_STRAT_OFFLINE", raising=False)
    monkeypatch.delenv("F1_STRAT_NO_FIRST_RUN", raising=False)
    race_dir = data_root / "raw" / "2025" / "Melbourne"
    existing = {
        *(f"models/{name}" for name in data_cache._CRITICAL_MODEL_FILES),
        *data_cache._STRATEGY_SUPPORT_FILES,
        "processed/laps_featured_2025.parquet",
        "raw/2025/Melbourne/laps.parquet",
        "raw/2025/Melbourne/metadata.json",
    }
    for path in existing - {missing}:
        target = data_root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(path, encoding="utf-8")

    def download(*, local_dir, allow_patterns, ignore_patterns, **kwargs):
        snapshot = [f"data/{path}" for path in existing | {missing}]
        for path in filter_repo_objects(
            snapshot, allow_patterns=allow_patterns, ignore_patterns=ignore_patterns
        ):
            target = Path(local_dir) / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(path, encoding="utf-8")

    monkeypatch.setattr(huggingface_hub, "snapshot_download", download)

    assert data_cache.ensure_strategy_data(2025, "Melbourne", show_progress=False) == race_dir
    assert (data_root / missing).read_text(encoding="utf-8") == f"data/{missing}"
    assert (race_dir / "metadata.json").read_text(
        encoding="utf-8"
    ) == "raw/2025/Melbourne/metadata.json"


@pytest.mark.parametrize("setting", ["F1_STRAT_OFFLINE", "F1_STRAT_NO_FIRST_RUN"])
def test_missing_race_reports_the_selection_when_downloads_are_disabled(
    tmp_path, monkeypatch, setting
):
    monkeypatch.setenv("F1_STRAT_DATA_ROOT", str(tmp_path / "assets"))
    monkeypatch.setenv(setting, "1")

    def unexpected_download(**kwargs):
        pytest.fail("Downloads were disabled")

    monkeypatch.setattr(huggingface_hub, "snapshot_download", unexpected_download)
    with pytest.raises(data_cache.RaceDataUnavailable, match="Lusail 2025"):
        data_cache.ensure_strategy_data(2025, "Lusail", show_progress=False)


def test_snapshot_without_selected_race_reports_missing_data(tmp_path, monkeypatch):
    monkeypatch.setenv("F1_STRAT_DATA_ROOT", str(tmp_path / "assets"))
    monkeypatch.delenv("F1_STRAT_OFFLINE", raising=False)
    monkeypatch.delenv("F1_STRAT_NO_FIRST_RUN", raising=False)
    monkeypatch.setattr(huggingface_hub, "snapshot_download", lambda **kwargs: kwargs["local_dir"])

    with pytest.raises(data_cache.RaceDataUnavailable, match="Yas Island 2025"):
        data_cache.ensure_strategy_data(2025, "Yas Island", show_progress=False)


def test_race_only_preparation_repairs_a_partial_directory(tmp_path, monkeypatch):
    monkeypatch.setenv("F1_STRAT_DATA_ROOT", str(tmp_path / "assets"))
    monkeypatch.delenv("F1_STRAT_OFFLINE", raising=False)
    race_dir = tmp_path / "assets" / "raw" / "2025" / "Yas_Island"
    race_dir.mkdir(parents=True)
    (race_dir / "metadata.json").write_text("{}", encoding="utf-8")

    def download(*, local_dir, allow_patterns, **kwargs):
        path = "data/raw/2025/Yas_Island/laps.parquet"
        assert list(filter_repo_objects([path], allow_patterns=allow_patterns)) == [path]
        target = Path(local_dir) / path
        target.parent.mkdir(parents=True)
        target.write_bytes(b"laps")

    monkeypatch.setattr(huggingface_hub, "snapshot_download", download)
    assert data_cache.ensure_race(2025, "Yas Island", show_progress=False) == race_dir
    assert (race_dir / "laps.parquet").read_bytes() == b"laps"


@pytest.mark.parametrize(("year", "gp"), [(2024, "Miami"), (2025, "*"), (2025, "Unknown GP")])
def test_invalid_strategy_race_is_rejected_before_download(tmp_path, monkeypatch, year, gp):
    monkeypatch.setenv("F1_STRAT_DATA_ROOT", str(tmp_path / "assets"))

    def unexpected_download(**kwargs):
        pytest.fail("An invalid race selection must never contact the Hub")

    monkeypatch.setattr(huggingface_hub, "snapshot_download", unexpected_download)
    with pytest.raises(ValueError):
        data_cache.ensure_strategy_data(year, gp)
