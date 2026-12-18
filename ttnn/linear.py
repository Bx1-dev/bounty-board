"""Reference model of the ttnn.linear fused-bias read bug and its fix.

Upstream bounty: tenstorrent/tt-metal#69167 ("[Bounty $3000] Fix ttnn.linear
fused-bias reads for DRAM width-sharded weights"), fixed by merged PR #69230
("matmul: read a fused bias by page id unless it is sharded like the DRAM
width-sharded weight").

Bug (pre-fix): with a WIDTH_SHARDED weight and a fused bias in the default DRAM
interleaved placement (what ``ttnn.from_torch(..., device=...)`` produces), the
matmul reader located the bias tile by the weight's DRAM bank. With more than
one weight tile per bank, most output tiles silently received another tile's
bias — no error. The 2D weight reader had the same class of bug (it carried no
sharding information at all, so every tile read the bank-0 bias).

Fix (PR #69230 semantics): when the bias is not sharded like the weight, read
the bias tile by page id through the bias tensor's own layout (TensorAccessor
page lookup), as merged #57169 did. When the bias IS sharded like the weight,
the page-id lookup resolves to the correct bank-local chunk. Both readers
(DRAM-sharded and 2D) are fixed. There is no TT_FATAL path — the default
interleaved ``[1, N]`` bias keeps working.

This module is a dependency-free simulation of that tile-indexing logic so the
board can exercise the acceptance criteria without building tt-metal. It is the
board-side counterpart of upstream PR #69230 and its 70-case test file.
"""

TILE_WIDTH = 4
NUM_BANKS = 4


def bias_slice(tile):
    """Tile-differentiating bias slice: every output tile gets a distinct bias.

    Upstream acceptance criterion 2 notes the existing fp32 partials-reload test
    uses a bias too small to catch the bug; these slices are large enough and
    distinct per tile so a wrong-tile read is always detectable.
    """
    return [100 * tile + j for j in range(TILE_WIDTH)]


def tiles_per_bank(num_tiles, num_banks=NUM_BANKS):
    """Weight tiles per DRAM bank under round-robin width sharding."""
    return (num_tiles + num_banks - 1) // num_banks


def build_bias(num_tiles, bias_layout, num_banks=NUM_BANKS):
    """Storage for the fused bias under a given layout.

    - ``interleaved`` (default ``[1, N]`` DRAM placement): one flat vector, not
      sharded across banks.
    - ``row_major_2d`` (``[N, 1]`` view): same flat storage, different view.
    - ``sharded_like_weight``: per-bank chunks, round-robin like the weight.
    """
    if bias_layout == "sharded_like_weight":
        banks = [[] for _ in range(num_banks)]
        for tile in range(num_tiles):
            banks[tile % num_banks].extend(bias_slice(tile))
        return banks
    flat = []
    for tile in range(num_tiles):
        flat.extend(bias_slice(tile))
    return flat


def _bank_of(tile, num_banks):
    return tile % num_banks


def read_bias_buggy(tile, bias_storage, bias_layout, weight_layout, num_banks=NUM_BANKS):
    """Pre-fix reader: locate the fused bias by the weight's DRAM bank.

    Reproduces tt-metal#69167. With more than one weight tile per bank this
    returns another tile's bias slice for most tiles, silently.
    """
    if weight_layout == "dram_sharded":
        bank = _bank_of(tile, num_banks)
    else:
        # The 2D weight reader carried no sharding information: bank 0 always.
        bank = 0
    if bias_layout == "sharded_like_weight":
        chunk = bias_storage[bank]
        return list(chunk[:TILE_WIDTH])
    return list(bias_storage[bank * TILE_WIDTH:(bank + 1) * TILE_WIDTH])


def read_bias_fixed(tile, bias_storage, bias_layout, weight_layout="dram_sharded", num_banks=NUM_BANKS):
    """Fixed reader (PR #69230): page-id lookup through the bias's own layout.

    The page id resolves the bias tile regardless of the weight layout (the
    weight_layout argument is accepted for signature parity with the buggy
    reader and is not needed here). When the bias is sharded like the weight,
    the page id resolves to the correct bank-local chunk; when it is not
    sharded (interleaved or 2D view), the page id indexes the flat storage
    directly. Never raises: the default interleaved ``[1, N]`` bias keeps
    working (no TT_FATAL path).
    """
    if bias_layout == "sharded_like_weight":
        bank = _bank_of(tile, num_banks)
        within = tile // num_banks
        chunk = bias_storage[bank]
        start = within * TILE_WIDTH
        return list(chunk[start:start + TILE_WIDTH])
    start = tile * TILE_WIDTH
    return list(bias_storage[start:start + TILE_WIDTH])


def linear(x, weight, bias_layout=None, *, weight_layout="dram_sharded",
           num_banks=NUM_BANKS, reader="fixed"):
    """Per-output-tile linear with optional fused bias.

    ``bias_layout=None`` means no fused bias (plain matmul). Otherwise the bias
    is built in that layout and each output tile adds the slice the selected
    reader locates for it: ``reader="buggy"`` reproduces the pre-fix bank-indexed
    read, ``reader="fixed"`` uses the page-id read (merged PR #69230 semantics).
    """
    num_tiles = len(weight)
    bias_storage = None if bias_layout is None else build_bias(num_tiles, bias_layout, num_banks)
    read = read_bias_fixed if reader == "fixed" else read_bias_buggy
    outputs = []
    for tile, w_tile in enumerate(weight):
        base = sum(xv * wv for xv, wv in zip(x, w_tile))
        if bias_storage is None:
            outputs.append([base] * TILE_WIDTH)
            continue
        bias = read(tile, bias_storage, bias_layout, weight_layout, num_banks)
        outputs.append([base + bv for bv in bias])
    return outputs
