"""pytest configuration and shared fixtures."""

from __future__ import annotations

import pytest


def pytest_configure(config):
    config.addinivalue_line("markers", "requires_torch: marks tests that need PyTorch")
    config.addinivalue_line("markers", "requires_gpu: marks tests that need a CUDA GPU")
    config.addinivalue_line("markers", "requires_models: marks tests that need downloaded weights")


@pytest.fixture(scope="session")
def torch_available():
    try:
        import torch
        return True
    except ImportError:
        return False


@pytest.fixture(scope="session")
def cuda_available(torch_available):
    if not torch_available:
        return False
    import torch
    return torch.cuda.is_available()
