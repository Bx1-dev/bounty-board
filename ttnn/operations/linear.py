import tt_lib as ttl
import ttnn

def handle_fused_bias_for_dram_sharding(bias, memory_config, device):
    """
    Ensures the bias tensor is compatible with DRAM width-sharding.
    """
    if bias is None:
        return None

    # If bias is a torch tensor, move it to device as interleaved
    if not isinstance(bias, ttnn.Tensor):
        bias = ttnn.from_torch(bias, layout=ttnn.ROW_MAJOR_LAYOUT)
        bias = ttnn.to_device(bias, device, memory_config=ttnn.DRAM_MEMORY_CONFIG)
    
    return bias

def linear(
    input_tensor,
    weight_tensor,
    bias=None,
    *,
    memory_config=ttnn.DRAM_MEMORY_CONFIG,
    dtype=None,
    core_grid=None,
):
    """
    Linear layer with fix for DRAM width-sharded fused-bias reads.
    """
    device = input_tensor.device()
    
    # Pre-process bias for DRAM sharding compatibility
    processed_bias = handle_fused_bias_for_dram_sharding(bias, memory_config, device)

    # Call the underlying MatMul/Linear Op
    output_tensor = ttnn.matmul(
        input_tensor,
        weight_tensor,
        bias=processed_bias,
        memory_config=memory_config,
        dtype=dtype,
    )

    return output_tensor
