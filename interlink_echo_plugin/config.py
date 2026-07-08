"""
Configuration for the Echo interLink plugin.

Mirrors the config-file approach of the interlink-docker-plugin and
interlink-slurm-plugin: a flat YAML file with PascalCase keys, resolved
with the same precedence as ``NewSlurmConfig()`` in
``pkg/slurm/func.go``::

    ECHOCONFIGPATH env -> /etc/interlink/EchoConfig.yaml -> built-in defaults

Selected fields can be overridden by environment variables (applied last),
matching how the Go plugins let e.g. ``SIDECARPORT`` override ``SidecarPort``.

Unlike the Go plugins, which exit if the config file is missing, if no
config file is found the plugin runs on built-in defaults so the
zero-config quick-start (``uvicorn interlink_echo_plugin:app``) keeps working.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field

_DEFAULT_CONFIG_PATH = "/etc/interlink/EchoConfig.yaml"


def _to_bool(val: str) -> bool:
    return val.strip().lower() in ("1", "true", "yes", "on")


class EchoConfig(BaseModel):
    """Runtime configuration for the echo plugin.

    Field names mirror the PascalCase keys used in the docker/slurm plugin
    YAML files (``SidecarPort``, ``DataRootFolder``, ...); the echo-specific
    lifecycle tuning (``WaitSeconds``/``RunSeconds``/``ExitCode``) is appended.
    """

    # --- Fields shared with the docker/slurm plugin configs ---
    sidecar_port: str = Field(default="4000", alias="SidecarPort")
    socket: str = Field(default="", alias="Socket")
    export_pod_data: bool = Field(default=True, alias="ExportPodData")
    command_prefix: str = Field(default="", alias="CommandPrefix")
    data_root_folder: str = Field(default="./echo-data/", alias="DataRootFolder")
    namespace: str = Field(default="vk", alias="Namespace")
    verbose_logging: bool = Field(default=True, alias="VerboseLogging")
    errors_only_logging: bool = Field(default=False, alias="ErrorsOnlyLogging")

    # --- Echo-specific: simulated SLURM-style lifecycle timing ---
    # A pod is Waiting for WaitSeconds, Running for RunSeconds, then
    # Terminated with ExitCode.
    wait_seconds: float = Field(default=2.0, alias="WaitSeconds")
    run_seconds: float = Field(default=5.0, alias="RunSeconds")
    exit_code: int = Field(default=0, alias="ExitCode")

    model_config = ConfigDict(populate_by_name=True)


# env var -> (python field name, coercer)
_ENV_OVERRIDES: dict[str, tuple[str, Callable[[str], Any]]] = {
    "SIDECARPORT": ("sidecar_port", str),
    "DATAROOTFOLDER": ("data_root_folder", str),
    "NAMESPACE": ("namespace", str),
    "VERBOSELOGGING": ("verbose_logging", _to_bool),
    "ERRORSONLYLOGGING": ("errors_only_logging", _to_bool),
    "ECHO_WAIT_SECONDS": ("wait_seconds", float),
    "ECHO_RUN_SECONDS": ("run_seconds", float),
    "ECHO_EXIT_CODE": ("exit_code", int),
}


def _apply_env_overrides(cfg: EchoConfig) -> EchoConfig:
    """Apply environment-variable overrides on top of the file/defaults."""
    data = cfg.model_dump()
    for env_var, (field, coercer) in _ENV_OVERRIDES.items():
        val = os.environ.get(env_var)
        if val is not None:
            data[field] = coercer(val)
    return EchoConfig.model_validate(data)


def load_config() -> EchoConfig:
    """
    Load configuration, mirroring ``NewSlurmConfig()`` precedence:

      ``ECHOCONFIGPATH`` env -> ``/etc/interlink/EchoConfig.yaml`` -> defaults.

    Env-var overrides are applied last.
    """
    path = os.environ.get("ECHOCONFIGPATH") or _DEFAULT_CONFIG_PATH

    if os.path.isfile(path):
        with open(path) as fh:
            raw = yaml.safe_load(fh) or {}
        cfg = EchoConfig.model_validate(raw)
    else:
        cfg = EchoConfig()

    return _apply_env_overrides(cfg)


# Singleton loaded once at import time (mirrors ``var SlurmConfigInst`` in func.go)
config = load_config()
