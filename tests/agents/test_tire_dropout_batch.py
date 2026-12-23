"""Verify sample ordering, state isolation and N26's public output."""

import os
from itertools import islice
from pathlib import Path

import pandas as pd
import pytest
import torch
from torch import nn

from src.agents import tire_dropout
from src.agents.tire_dropout import TireDegTCN, _dropout_scales, _sample_mc_predictions

ROOT = Path(__file__).resolve().parents[2]
DATA = Path(os.environ.get("F1_STRAT_DATA_ROOT", ROOT / "data"))
FEATURED = DATA / "processed/laps_featured_2025.parquet"
LUSAIL = DATA / "raw/2025/Lusail"
ROUTING = DATA / "models/tire_degradation/routing_config.json"


@pytest.mark.parametrize("seed", [42, *range(10)])
def test_private_dropout_scales_match_native_scalar_draws(seed):
    model = TireDegTCN(3, d_model=8, n_layers=2)
    sample = torch.ones(1, 7, 8).transpose(1, 2)
    drops = [conv.drop for block in model.blocks for conv in block.net]
    with torch.random.fork_rng(devices=[]):
        torch.random.default_generator.manual_seed(seed)
        expected = [[drop(sample) for drop in drops] for _ in range(50)]
    rng = torch.get_rng_state()

    scales = _dropout_scales(model, torch.ones(1, 7, 3), 50, seed)

    assert torch.equal(rng, torch.get_rng_state())
    for layer, scale in enumerate(scales):
        assert torch.equal(scale, torch.cat([draw[layer] for draw in expected]))


def test_batched_forward_keeps_draw_order_rng_and_mixed_modes():
    model = TireDegTCN(3, d_model=8, n_layers=1, kernel_size=1).eval()
    first, second = model.blocks[0].net
    with torch.no_grad():
        for param in model.parameters():
            param.zero_()
        first.norm.bias.fill_(1)
        second.conv.weight[0, 0, 0] = 1
        second.norm.weight.fill_(1)
        model.output_head.weight[0, 0] = 1
    first.drop.train()
    tensor = torch.ones(1, 8, 3)
    with torch.random.fork_rng(devices=[]), torch.no_grad():
        torch.random.default_generator.manual_seed(42)
        model.train()
        expected = [model(tensor).item() for _ in range(50)]
    model.eval()
    first.drop.train()
    rng = torch.get_rng_state()

    assert _sample_mc_predictions(model, tensor, 50, 42, preserve_rng=True) == expected

    assert len(set(expected)) > 1
    assert torch.equal(rng, torch.get_rng_state())
    assert not model.training
    assert first.drop.training
    assert not second.drop.training


class UnsupportedDropoutModel(nn.Module):
    def __init__(self) -> None:
        super().__init__()
        self.dropout = nn.Dropout(0.25)

    def forward(self, tensor: torch.Tensor) -> torch.Tensor:
        return self.dropout(tensor).sum(dim=(1, 2))


def test_unsupported_model_keeps_scalar_draws_and_mixed_modes():
    model = UnsupportedDropoutModel().train()
    model.dropout.eval()
    tensor = torch.arange(24, dtype=torch.float32).reshape(1, 8, 3)
    reference = UnsupportedDropoutModel().train()
    with torch.random.fork_rng(devices=[]):
        torch.random.default_generator.manual_seed(42)
        expected = [reference(tensor).item() for _ in range(50)]
    rng = torch.get_rng_state()

    assert _sample_mc_predictions(model, tensor, 50, 42, preserve_rng=True) == expected

    assert torch.equal(rng, torch.get_rng_state())
    assert model.training
    assert not model.dropout.training


def test_tcn_without_dropout_layers_still_returns_every_draw():
    model = TireDegTCN(3, d_model=8, n_layers=0).eval()
    tensor = torch.ones(1, 8, 3)
    with torch.no_grad():
        expected = model(tensor).item()

    assert _sample_mc_predictions(model, tensor, 50, 42, preserve_rng=True) == [expected] * 50


def test_scalar_failure_restores_rng_and_mixed_modes():
    model = nn.Sequential(nn.Dropout(), nn.Linear(4, 1)).eval()
    model[0].train()
    rng = torch.get_rng_state()

    with pytest.raises(RuntimeError, match="mat1 and mat2 shapes cannot be multiplied"):
        _sample_mc_predictions(model, torch.ones(1, 8, 3), 50, 42, preserve_rng=True)

    assert torch.equal(rng, torch.get_rng_state())
    assert not model.training
    assert model[0].training
    assert not model[1].training


def test_batched_failure_keeps_rng_and_modes():
    model = TireDegTCN(4, d_model=8, n_layers=1).eval()
    model.blocks[0].net[0].drop.train()
    rng = torch.get_rng_state()
    modes = [module.training for module in model.modules()]

    with pytest.raises(RuntimeError, match="mat1 and mat2 shapes cannot be multiplied"):
        _sample_mc_predictions(model, torch.ones(1, 8, 3), 50, 42, preserve_rng=True)

    assert torch.equal(rng, torch.get_rng_state())
    assert [module.training for module in model.modules()] == modes


@pytest.mark.data
@pytest.mark.skipif(
    not (ROUTING.exists() and FEATURED.exists() and (LUSAIL / "laps.parquet").exists()),
    reason="needs local tire bundles and Lusail 2025 replay",
)
def test_n26_public_output_matches_scalar_for_fixed_seeds(monkeypatch):
    from src.f1_strat_manager.laps_augment import augment_featured_laps
    from src.simulation.replay_engine import RaceReplayEngine
    from src.strategy.inference.direct_models import _tire_agent, run_tire
    from src.strategy.inference.scoping import _scope_laps_to_gp

    replay = RaceReplayEngine(LUSAIL, "NOR", "McLaren", interval_seconds=0.0)
    state = next(islice(replay.replay(), 11, 12))
    featured = augment_featured_laps(pd.read_parquet(FEATURED), 2025, data_root=DATA)
    laps = _scope_laps_to_gp(featured, state)
    agent = _tire_agent()
    rng = torch.get_rng_state()

    for seed in [42, *range(10)]:
        monkeypatch.setattr(agent.cfg, "mc_seed", seed)
        with monkeypatch.context() as scalar:
            scalar.setattr(tire_dropout, "_MC_BATCH_SIZE", 1)
            expected = run_tire(state, laps, profile="fast")
        observed = run_tire(state, laps, profile="fast")
        assert expected.cumulative_deg_s is not None
        assert observed == expected

    assert torch.equal(rng, torch.get_rng_state())
