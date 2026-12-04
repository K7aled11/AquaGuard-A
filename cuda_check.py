
import torch
import traceback

print("=" * 45)
print("AquaGuard AI - CUDA Diagnostic")
print("=" * 45)

print("PyTorch version:", torch.__version__)
print("CUDA runtime:", torch.version.cuda)
print("CUDA available:", torch.cuda.is_available())

try:
    print("GPU count:", torch.cuda.device_count())

    torch.cuda.init()

    print("GPU name:", torch.cuda.get_device_name(0))
    print("GPU capability:", torch.cuda.get_device_capability(0))
    print("Supported architectures:", torch.cuda.get_arch_list())

    print("\nTesting GPU calculation...")

    x = torch.randn((512, 512), device="cuda")
    y = x @ x

    torch.cuda.synchronize()

    print("GPU calculation: SUCCESS")
    print("Test result:", y[0, 0].item())

except Exception as error:
    print("\nGPU calculation: FAILED")
    print("Error:", repr(error))
    traceback.print_exc()

print("=" * 45)
