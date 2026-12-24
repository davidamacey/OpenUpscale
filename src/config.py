"""Configuration loading and merging.

Merge order (highest priority wins):
  1. configs/default.yaml       (base)
  2. configs/presets/<preset>.yaml
  3. configs/shows/<show>.yaml  (per-show overrides)
  4. Inline overrides dict      (from CLI args)
"""

from __future__ import annotations

import copy
import logging
from pathlib import Path
from typing import Any

import yaml

logger = logging.getLogger("upscaler.config")

# Default location for config files (relative to project root)
_CONFIG_DIR = Path(__file__).parent.parent / "configs"


def _deep_merge(base: dict, override: dict) -> dict:
    """Deep-merge override into base. Override values take priority."""
    result = copy.deepcopy(base)
    for key, val in override.items():
        if key in result and isinstance(result[key], dict) and isinstance(val, dict):
            result[key] = _deep_merge(result[key], val)
        else:
            result[key] = copy.deepcopy(val)
    return result


def load_yaml(path: Path) -> dict:
    with open(path, encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    return data


def load_config(
    *,
    preset: str | None = None,
    show_config: Path | None = None,
    extra_config: Path | None = None,
    overrides: dict[str, Any] | None = None,
    config_dir: Path | None = None,
) -> dict[str, Any]:
    """Load and merge configuration from default → preset → show → overrides.

    Args:
        preset: Preset name (fast, balanced, quality). None = use defaults.
        show_config: Path to a show-specific YAML config. None = skip.
        extra_config: Any additional config file to layer on top.
        overrides: Dict of key/value overrides applied last (CLI args).
        config_dir: Root of configs/ directory. Defaults to project configs/.

    Returns:
        Merged configuration dict.
    """
    cd = config_dir or _CONFIG_DIR

    # 1. Base defaults
    default_path = cd / "default.yaml"
    if not default_path.exists():
        raise FileNotFoundError(f"Default config not found: {default_path}")

    config = load_yaml(default_path)
    logger.debug("Loaded base config: %s", default_path)

    # 2. Preset
    if preset:
        preset_path = cd / "presets" / f"{preset}.yaml"
        if not preset_path.exists():
            raise FileNotFoundError(
                f"Preset '{preset}' not found: {preset_path}\n"
                f"Available presets: fast, balanced, quality"
            )
        config = _deep_merge(config, load_yaml(preset_path))
        logger.debug("Applied preset: %s", preset)

    # 3. Show config
    if show_config is not None:
        show_config = Path(show_config)
        if not show_config.exists():
            raise FileNotFoundError(f"Show config not found: {show_config}")
        config = _deep_merge(config, load_yaml(show_config))
        logger.debug("Applied show config: %s", show_config)

    # 4. Extra config
    if extra_config is not None:
        extra_config = Path(extra_config)
        if extra_config.exists():
            config = _deep_merge(config, load_yaml(extra_config))
            logger.debug("Applied extra config: %s", extra_config)

    # 5. CLI overrides (flat key=value or nested dict)
    if overrides:
        config = _deep_merge(config, overrides)

    _validate_config(config)
    return config


def _validate_config(config: dict) -> None:
    """Basic validation of required config fields."""
    sr_cfg = config.get("super_resolution", {})
    model = sr_cfg.get("model", "")
    scale = sr_cfg.get("scale", 4)

    if scale not in (2, 4):
        raise ValueError(f"super_resolution.scale must be 2 or 4, got: {scale}")

    enc_cfg = config.get("encoding", {})
    crf = enc_cfg.get("crf", 18)
    if not (0 <= crf <= 51):
        raise ValueError(f"encoding.crf must be 0-51, got: {crf}")
