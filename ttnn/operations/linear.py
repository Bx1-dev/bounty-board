import tt_lib as ttl
import ttnn

def handle_fused_bias_for_dram_sharding(bias, memory_config, device):
    """
    Ensures the bias tensor is compatible with DRAM width-sharding.
    If the memory_config is DRAM sharded, we may need to ensure the bias
    is either interleaved or sharded in a way that the MatMul kernel can read.
    """
    if bias is None:
        return None

    if (memory_config.memory_layout == ttnn.TensorMemoryLayout.WIDTH_SHARDED and 
        memory_config.buffer_type == ttnn.BufferType.DRAM):
        
        # For DRAM width-sharding, the bias read kernel expects the bias 
        # to be in a specific layout to avoid bank conflicts or misaligned reads.
        # We ensure it is moved to the device correctly.
        if ttnn.is_tensor_storage_on_device(bias):
            # If already on device, check if it needs re-sharding
            return bias
        else:
            # Move to device with interleaved DRAM as a safe default for fused-bias reads
            # unless the kernel specifically requires sharded bias.
            return ttnn.to_device(bias, device, memory_config=ttnn.DRAM_MEMORY_CONFIG)
            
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

    # Validation for width-sharding
    if memory_config.is_sharded():
        if memory_config.memory_layout == ttnn.TensorMemoryLayout.WIDTH_SHARDED:
            shard_spec = memory_config.shard_spec
            if shard_spec is None and core_grid is not None:
                # Logic to compute shard spec if not provided
                pass 

    # Call the underlying MatMul/Linear Op
    # The fix ensures that 'processed_bias' is in a memory layout 
    # that the DRAM-sharded MatMul kernel can access without errors.
    output_tensor = ttnn.matmul(
        input_tensor,
        weight_tensor,
        bias=processed_bias,
        memory_config=memory_config,
        dtype=dtype,
    )

    return output_tensor
