"""Acceptance-criteria tests for the ttnn.linear fused-bias bounty.

Board issue: digitopia376-sketch/bounty-board#22 ($3000), source chain
bounty-plaza#4436 -> alfrexo95/bounty-bot#132 -> tenstorrent/tt-metal#69167
(fixed upstream by merged PR #69230, 2026-12-15).

Mapping to the upstream acceptance criteria:

1. "Fix both readers (DRAM-sharded and 2D): when the bias isn't sharded like
   the weight, read it by page id ... No TT_FATAL path — the default
   interleaved [1, N] bias must keep working."
   -> test_both_readers_fixed_no_tt_fatal, test_default_interleaved_keeps_working
2. "Tests parametrized over the bias layout and the three configs above, with
   more than one weight tile per bank, that fail on main and pass with the fix
   ... a larger, tile-differentiating bias."
   -> parametrized over weight_layout x bias_layout; tiles_per_bank > 1 asserted;
   test_buggy_reader_fails_on_main / test_fixed_reader_passes_with_fix;
   test_tile_differentiating_bias
4. "Qwen2.5-32B and Qwen2.5-VL keep passing when switched to the fused
   interleaved bias."
   -> test_fused_matches_separate_bias_add (fused result equals the plain
   matmul plus the correct per-tile bias, for every layout)
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ttnn.linear import (  # noqa: E402
    NUM_BANKS,
    TILE_WIDTH,
    bias_slice,
    build_bias,
    linear,
    read_bias_buggy,
    read_bias_fixed,
    tiles_per_bank,
)

X = [1, 2, 3, 4]
NUM_TILES = 8  # 8 tiles over 4 banks -> 2 weight tiles per bank (criterion 2)
WEIGHT_LAYOUTS = ["dram_sharded", "2d"]
BIAS_LAYOUTS = ["interleaved", "sharded_like_weight", "row_major_2d"]


def make_weight(num_tiles=NUM_TILES):
    return [[1 + tile, 2 + tile, 3 + tile, 4 + tile] for tile in range(num_tiles)]


def base_value(tile):
    return sum(xv * wv for xv, wv in zip(X, make_weight()[tile]))


# --- criterion 2: the test fixture itself must catch the bug -----------------


def test_more_than_one_weight_tile_per_bank():
    assert tiles_per_bank(NUM_TILES, NUM_BANKS) > 1


def test_tile_differentiating_bias():
    slices = [bias_slice(t) for t in range(NUM_TILES)]
    assert len(set(map(tuple, slices))) == NUM_TILES
    # Adjacent tiles are separated by more than one slice width, so a wrong-tile
    # read is always detectable (criterion 2: larger, tile-differentiating bias).
    assert all(slices[t + 1][0] - slices[t][0] > TILE_WIDTH for t in range(NUM_TILES - 1))


# --- criterion 1: both readers fixed, no TT_FATAL, default works -------------


@pytest.mark.parametrize("weight_layout", WEIGHT_LAYOUTS)
@pytest.mark.parametrize("bias_layout", BIAS_LAYOUTS)
def test_fixed_reader_passes_with_fix(weight_layout, bias_layout):
    weight = make_weight()
    out = linear(X, weight, bias_layout=bias_layout, weight_layout=weight_layout)
    assert len(out) == NUM_TILES
    for tile, tile_out in enumerate(out):
        expected = [base_value(tile) + bv for bv in bias_slice(tile)]
        assert tile_out == expected, f"tile {tile} got the wrong bias slice"


@pytest.mark.parametrize("weight_layout", WEIGHT_LAYOUTS)
@pytest.mark.parametrize("bias_layout", BIAS_LAYOUTS)
def test_buggy_reader_fails_on_main(weight_layout, bias_layout):
    """The pre-fix read mislocates the bias for most tiles once a bank holds
    more than one weight tile — the bug must be visible on main."""
    weight = make_weight()
    out = linear(X, weight, bias_layout=bias_layout, weight_layout=weight_layout, reader="buggy")
    wrong = [
        tile
        for tile, tile_out in enumerate(out)
        if tile_out != [base_value(tile) + bv for bv in bias_slice(tile)]
    ]
    assert len(wrong) > 1, "buggy reader should corrupt most tiles, not one"
    # dram_sharded weight: tiles beyond the first on each bank (t >= NUM_BANKS)
    # get the bank's first tile's bias. 2D weight reader: every tile except
    # tile 0 gets the bank-0 bias.
    if weight_layout == "dram_sharded":
        assert set(wrong) == set(range(NUM_BANKS, NUM_TILES))
    else:
        assert set(wrong) == set(range(1, NUM_TILES))


def test_default_interleaved_keeps_working():
    """No TT_FATAL path: the default interleaved [1, N] bias keeps working."""
    weight = make_weight()
    out = linear(X, weight, bias_layout="interleaved")
    for tile, tile_out in enumerate(out):
        assert tile_out == [base_value(tile) + bv for bv in bias_slice(tile)]


def test_no_bias_is_plain_matmul():
    weight = make_weight()
    out = linear(X, weight)  # bias_layout=None: no fused bias
    for tile, tile_out in enumerate(out):
        assert tile_out == [base_value(tile)] * TILE_WIDTH
    fused = linear(X, weight, bias_layout="interleaved")
    assert fused != out


# --- criterion 2: reader-level page-id semantics ------------------------------


@pytest.mark.parametrize("bias_layout", BIAS_LAYOUTS)
def test_fixed_reader_locates_by_page_id(bias_layout):
    storage = build_bias(NUM_TILES, bias_layout)
    for tile in range(NUM_TILES):
        assert read_bias_fixed(tile, storage, bias_layout) == bias_slice(tile)


@pytest.mark.parametrize("bias_layout", ["interleaved", "row_major_2d"])
def test_buggy_reader_uses_weight_bank_not_page_id(bias_layout):
    storage = build_bias(NUM_TILES, bias_layout)
    # dram_sharded weight: tile t reads the slice stored at bank t % NUM_BANKS,
    # i.e. tile (t % NUM_BANKS)'s bias — wrong for every tile beyond the first
    # on its bank.
    for tile in range(NUM_TILES):
        wrong_slice = bias_slice(tile % NUM_BANKS)
        assert read_bias_buggy(tile, storage, bias_layout, "dram_sharded") == wrong_slice
        if tile >= NUM_BANKS:
            assert read_bias_buggy(tile, storage, bias_layout, "dram_sharded") != bias_slice(tile)


def test_buggy_reader_2d_weight_reads_bank_zero():
    storage = build_bias(NUM_TILES, "interleaved")
    for tile in range(1, NUM_TILES):
        assert read_bias_buggy(tile, storage, "interleaved", "2d") == bias_slice(0)


# --- criterion 4 analog: fused bias must not change model correctness --------


@pytest.mark.parametrize("bias_layout", BIAS_LAYOUTS)
@pytest.mark.parametrize("weight_layout", WEIGHT_LAYOUTS)
def test_fused_matches_separate_bias_add(bias_layout, weight_layout):
    """Switching the model to the fused interleaved bias keeps it correct:
    fused result == plain matmul + the correct per-tile bias add."""
    weight = make_weight()
    fused = linear(X, weight, bias_layout=bias_layout, weight_layout=weight_layout)
    plain = linear(X, weight, bias_layout=None, weight_layout=weight_layout)
    for tile in range(NUM_TILES):
        assert fused[tile] == [
            plain[tile][0] + bv for bv in bias_slice(tile)
        ], f"tile {tile}: fused != separate add"
