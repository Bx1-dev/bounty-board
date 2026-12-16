import pytest
import torch
import ttnn
from models.utility_functions import comp_pcc

@pytest.mark.parametrize("batch_size", [1])
@pytest.mark.parametrize("in_features", [128, 64])
@pytest.mark.parametrize("out_features", [64, 128])
@pytest.mark.parametrize("use_bias", [True])
def test_linear_fused_bias_read(device, batch_size, in_features, out_features, use_bias):
    # Prepare Input
    input_shape = [batch_size, in_features]
    torch_input = torch.randn(input_shape).bfloat16()
    tt_input = ttnn.from_torch(torch_input, layout=ttnn.TILE_LAYOUT, device=device)

    # Prepare Weights
    weight_shape = [in_features, out_features]
    torch_weight = torch.randn(weight_shape).bfloat16()
    tt_weight = ttnn.from_torch(torch_weight, layout=ttnn.TILE_LAYOUT, device=device)

    # Prepare Bias
    torch_bias = None
    tt_bias = None
    if use_bias:
        torch_bias = torch.randn((out_features,)).bfloat16()
        # Intentional Row Major to test the fix's layout conversion
        tt_bias = ttnn.from_torch(torch_bias.reshape(1, out_features), layout=ttnn.ROW_MAJOR_LAYOUT, device=device)

    # Run TTNN Linear
    tt_output = ttnn.linear(
        tt_input,
        tt_weight,
        bias=tt_bias,
        use_fused_bias=True
    )
    tt_output_torch = ttnn.to_torch(tt_output)

    # Reference PyTorch Linear
    torch_output = torch.nn.functional.linear(torch_input, torch_weight.t(), torch_bias)

    # Comparison
    pcc_passed, pcc_msg = comp_pcc(torch_output, tt_output_torch, 0.99)
    print(f"PCC: {pcc_msg}")
    
    assert pcc_passed, f"PCC failed: {pcc_msg}"

if __name__ == "__main__":
    # For manual debugging
    device = ttnn.open_device(device_id=0)
    test_linear_fused_bias_read(device, 1, 128, 64, True)
    ttnn.close_device(device)
