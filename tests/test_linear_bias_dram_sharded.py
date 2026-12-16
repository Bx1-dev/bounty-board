import pytest
import torch
import ttnn
from models.utility_functions import comp_pcc

@pytest.mark.parametrize("batch_size", [1])
@pytest.mark.parametrize("in_features", [1024])
@pytest.mark.parametrize("out_features", [1024])
def test_linear_bias_dram_width_sharded(device, batch_size, in_features, out_features):
    # 1. Prepare Input and Weights
    torch_input = torch.randn((batch_size, in_features), dtype=torch.bfloat16)
    torch_weight = torch.randn((in_features, out_features), dtype=torch.bfloat16)
    torch_bias = torch.randn((out_features,), dtype=torch.bfloat16)

    # 2. CPU Reference
    torch_output = torch.nn.functional.linear(torch_input, torch_weight, torch_bias)

    # 3. TTNN Tensors
    # Ensure input is on device
    input_tensor = ttnn.from_torch(torch_input, layout=ttnn.TILE_LAYOUT, device=device)
    weight_tensor = ttnn.from_torch(torch_weight, layout=ttnn.TILE_LAYOUT, device=device)
    # Bias should be kept as a torch tensor or moved to device appropriately by the op
    # We pass it as a torch tensor to allow the op to handle the memory config
    
    # 4. Define DRAM Width-Sharded Memory Config
    # Shard shape must be tile-aligned: [batch_size, out_features // num_cores_x]
    # 1024 / 8 = 128 (which is 4 tiles)
    num_cores_x = 8 
    shard_grid = ttnn.CoreRangeSet({ttnn.CoreRange(ttnn.CoreCoord(0, 0), ttnn.CoreCoord(num_cores_x - 1, 0))})
    shard_spec = ttnn.ShardSpec(shard_grid, [batch_size, out_features // num_cores_x], ttnn.ShardOrientation.ROW_MAJOR, False)
    
    dram_sharded_config = ttnn.MemoryConfig(
        memory_layout=ttnn.TensorMemoryLayout.WIDTH_SHARDED,
        buffer_type=ttnn.BufferType.DRAM,
        shard_spec=shard_spec
    )

    # 5. Run Linear Op
    output_tensor = ttnn.linear(
        input_tensor,
        weight_tensor,
        bias=torch_bias,
        memory_config=dram_sharded_config
    )

    # 6. Verify
    tt_output = ttnn.to_torch(output_tensor)
    
    passing, output_pcc = comp_pcc(torch_output, tt_output, 0.99)
    print(f"PCC: {output_pcc}")
    
    assert passing, f"PCC {output_pcc} is too low"
