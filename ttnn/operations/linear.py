import ttnn
from typing import Optional

def linear(
    input_tensor: ttnn.Tensor,
    weight_tensor: ttnn.Tensor,
    *,
    bias: Optional[ttnn.Tensor] = None,
    memory_config: ttnn.MemoryConfig = ttnn.DRAM_MEMORY_CONFIG,
    dtype: Optional[ttnn.DataType] = None,
    use_fused_bias: bool = True
) -> ttnn.Tensor:
    """
    Linear operation with fused bias support for Tenstorrent AI Accelerators.
    """
    device = input_tensor.device()
    
    # 1. Validate and Prepare Weight Tensor
    if weight_tensor.layout != ttnn.TILE_LAYOUT:
        weight_tensor = ttnn.to_layout(weight_tensor, ttnn.TILE_LAYOUT)
    
    # 2. Handle Fused Bias Logic
    fused_bias = None
    if bias is not None:
        # Ensure bias is on the same device
        if ttnn.get_device(bias) != device:
            bias = ttnn.to_device(bias, device)
            
        # The hardware kernel requires bias in TILE_LAYOUT for fusion
        if bias.layout != ttnn.TILE_LAYOUT:
            # We must pad the bias to tile boundaries (32) before converting to TILE_LAYOUT
            shape = list(bias.shape)
            width = shape[-1]
            if width % 32 != 0:
                padded_width = ((width + 31) // 32) * 32
                padding = [0] * (len(shape) * 2)
                padding[-(2 * 1) + 1] = padded_width - width
                bias = ttnn.pad(bias, padding, 0.0)
            bias = ttnn.to_layout(bias, ttnn.TILE_LAYOUT)
        
        if use_fused_bias:
            fused_bias = bias
            bias = None # Set to None so it's not applied as a separate op later

    # 3. Execute Matmul with Fusion
    # In ttnn, linear is optimized as a matmul(input, weight) + bias
    output = ttnn.matmul(
        input_tensor,
        weight_tensor,
        bias=fused_bias,
        memory_config=memory_config,
        dtype=dtype
    )

    # 4. Fallback for non-fused bias (if fusion was disabled or not possible)
    if bias is not None:
        output = ttnn.add(output, bias, memory_config=memory_config)

    return output
