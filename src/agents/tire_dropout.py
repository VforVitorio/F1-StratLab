"""CPU tyre TCN and the dropout sampler used at inference."""

from __future__ import annotations

from collections.abc import Iterator

import torch
import torch.nn as nn
import torch.nn.functional as F

from src.agents._shared_defaults import _TORCH_LOCK


# ─────────────────────────────────────────────────────────────────────────────
# TireDegTCN: reproduced from N10 (different state dict layout from legacy N09)
# ─────────────────────────────────────────────────────────────────────────────


class CausalConv1dBlock(nn.Module):
    """Single causal dilated convolution layer with left-side padding.

    Uses manual left-side padding instead of PyTorch's built-in padding to
    guarantee strict causality: no future timestep information leaks into
    the current prediction. This is critical for tire degradation modelling
    because the model is used at inference time with partial stint sequences
    where future laps are not yet observed.

    Args:
        in_ch: Number of input channels (feature dimension after projection).
        out_ch: Number of output channels.
        kernel_size: Convolutional kernel width; combined with dilation controls
            the effective receptive field.
        dilation: Dilation factor. Doubling dilation across layers (1, 2, 4, 8)
            gives exponential receptive field growth with linear parameter count.
        dropout: Dropout probability applied after GELU activation. Kept active
            at inference time for MC Dropout uncertainty estimation.
    """

    def __init__(
        self, in_ch: int, out_ch: int, kernel_size: int, dilation: int, dropout: float = 0.1
    ):
        super().__init__()
        self.pad = (kernel_size - 1) * dilation
        self.conv = nn.Conv1d(in_ch, out_ch, kernel_size, dilation=dilation, padding=0)
        self.norm = nn.LayerNorm(out_ch)
        self.drop = nn.Dropout(dropout)

    def forward(self, x: torch.Tensor, dropout_scale: torch.Tensor | None = None) -> torch.Tensor:
        x = F.pad(x, (self.pad, 0))
        x = self.conv(x)
        x = F.gelu(self.norm(x.transpose(1, 2)).transpose(1, 2))
        return self.drop(x) if dropout_scale is None else x * dropout_scale


class TCNResidualBlock(nn.Module):
    """Two stacked CausalConv1dBlocks with an additive residual connection.

    The residual shortcut allows gradients to flow unobstructed through deep
    stacks of dilated convolutions, preventing vanishing gradients and enabling
    the network to learn incremental refinements on top of the identity mapping.

    Args:
        ch: Number of channels (equal for input and output, no projection).
        kernel_size: Kernel size passed to both inner CausalConv1dBlocks.
        dilation: Dilation factor passed to both inner CausalConv1dBlocks.
        dropout: Dropout probability.
    """

    def __init__(self, ch: int, kernel_size: int, dilation: int, dropout: float = 0.1):
        super().__init__()
        self.net = nn.Sequential(
            CausalConv1dBlock(ch, ch, kernel_size, dilation, dropout),
            CausalConv1dBlock(ch, ch, kernel_size, dilation, dropout),
        )

    def forward(
        self, x: torch.Tensor, dropout_scales: Iterator[torch.Tensor] | None = None
    ) -> torch.Tensor:
        if dropout_scales is None:
            return F.relu(self.net(x) + x)
        residual = x
        for conv in self.net:
            x = conv(x, next(dropout_scales))
        return F.relu(x + residual)


class TireDegTCN(nn.Module):
    """Temporal Convolutional Network for tire degradation prediction.

    Architecture: linear input projection → stack of TCNResidualBlocks with
    exponentially increasing dilation (2^0, 2^1, …, 2^(n_layers-1)) → linear
    output head predicting a single scalar (FuelAdjustedDegAbsolute).

    Redefined here (not imported from src/) because the N10 fine-tuning exports
    use a different state dict layout than the legacy EnhancedTCN in
    src/strategy/models/tire_degradation_model.py.

    Serving can pass precomputed scales for MC Dropout without changing model mode.

    Args:
        n_features: Number of input features per timestep (42 in N10 exports).
        d_model: Hidden channel dimension after input projection (64 in N10).
        n_layers: Number of TCNResidualBlocks. Receptive field = kernel_size × (2^n_layers - 1).
        kernel_size: Convolutional kernel width (3 in N10).
        dropout: Dropout probability (0.1 in N10; must match training for MC calibration).
    """

    def __init__(
        self,
        n_features: int,
        d_model: int = 64,
        n_layers: int = 4,
        kernel_size: int = 3,
        dropout: float = 0.1,
    ):
        super().__init__()
        self.input_proj = nn.Linear(n_features, d_model)
        self.blocks = nn.ModuleList(
            [TCNResidualBlock(d_model, kernel_size, 2**i, dropout) for i in range(n_layers)]
        )
        self.output_head = nn.Linear(d_model, 1)

    def forward(
        self,
        x: torch.Tensor,
        mask: torch.Tensor | None = None,
        *,
        dropout_scales: tuple[torch.Tensor, ...] | None = None,
    ) -> torch.Tensor:
        x = self.input_proj(x).transpose(1, 2)
        if dropout_scales is None:
            for block in self.blocks:
                x = block(x)
        else:
            scales = iter(dropout_scales)
            for block in self.blocks:
                x = block(x, scales)
        return self.output_head(x.transpose(1, 2)[:, -1, :]).squeeze(-1)


_MC_BATCH_SIZE = 50
_BATCH_MODULE_TYPES = (
    TireDegTCN,
    TCNResidualBlock,
    CausalConv1dBlock,
    nn.Linear,
    nn.Conv1d,
    nn.LayerNorm,
    nn.Dropout,
    nn.Sequential,
    nn.ModuleList,
)


def _supports_batched_dropout(model: TireDegTCN, tensor: torch.Tensor) -> bool:
    if (
        not model.blocks
        or tensor.device.type != "cpu"
        or tensor.layout != torch.strided
        or tensor.dtype != torch.float32
        or tensor.ndim != 3
        or tensor.shape[0] != 1
        or tensor.shape[1] < 2
        or torch.is_autocast_enabled("cpu")
    ):
        return False
    for module in model.modules():
        if (
            type(module) not in _BATCH_MODULE_TYPES
            or "forward" in vars(module)
            or module._forward_pre_hooks
            or module._forward_hooks
        ):
            return False
        if isinstance(module, nn.Dropout) and (module.inplace or not 0 < module.p < 1):
            return False
        if isinstance(module, TCNResidualBlock) and len(module.net) != 2:
            return False
    return all(p.device.type == "cpu" and p.dtype == torch.float32 for p in model.parameters())


def _dropout_scales(
    model: TireDegTCN, tensor: torch.Tensor, n_mc: int, seed: int
) -> tuple[torch.Tensor, ...]:
    generator = torch.Generator(device="cpu").manual_seed(seed)
    keep_probs = [1 - conv.drop.p for block in model.blocks for conv in block.net]
    shape = (n_mc, tensor.shape[1], model.input_proj.out_features)
    # LayerNorm/GELU leave the scalar activation with channels as the fastest
    # dimension. Draw into that same layout in sample, block, dropout order.
    scales = tuple(tensor.new_empty(shape).transpose(1, 2) for _ in keep_probs)
    for draw in range(n_mc):
        for scale, keep in zip(scales, keep_probs, strict=True):
            scale[draw : draw + 1].bernoulli_(keep, generator=generator).div_(keep)
    return scales


def _sample_mc_predictions(
    model: nn.Module, tensor: torch.Tensor, n_mc: int, seed: int, *, preserve_rng: bool
) -> list[float]:
    with _TORCH_LOCK, torch.no_grad():
        if (
            preserve_rng
            and n_mc == 50
            and _MC_BATCH_SIZE > 1
            and type(model) is TireDegTCN
            and _supports_batched_dropout(model, tensor)
        ):
            scales = _dropout_scales(model, tensor, n_mc, seed)
            predictions = []
            for start in range(0, n_mc, _MC_BATCH_SIZE):
                chunk = tuple(s[start : start + _MC_BATCH_SIZE] for s in scales)
                predictions.extend(model(tensor, dropout_scales=chunk).tolist())
            return predictions

        modes = [(module, module.training) for module in model.modules()]
        with torch.random.fork_rng(devices=[], enabled=preserve_rng):
            if preserve_rng:
                torch.random.default_generator.manual_seed(seed)
            else:
                torch.manual_seed(seed)
            try:
                model.train()
                return [model(tensor).item() for _ in range(n_mc)]
            finally:
                for module, training in modes:
                    module.training = training
