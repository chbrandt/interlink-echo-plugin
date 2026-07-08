import textwrap

from interlink_echo_plugin.config import load_config

# Env vars that load_config() applies as overrides on top of the file/defaults.
_OVERRIDE_ENVS = [
    "SIDECARPORT",
    "DATAROOTFOLDER",
    "NAMESPACE",
    "VERBOSELOGGING",
    "ERRORSONLYLOGGING",
    "ECHO_WAIT_SECONDS",
    "ECHO_RUN_SECONDS",
    "ECHO_EXIT_CODE",
]


def _clear_overrides(monkeypatch):
    for var in _OVERRIDE_ENVS:
        monkeypatch.delenv(var, raising=False)


def test_defaults_when_no_file(monkeypatch, tmp_path):
    _clear_overrides(monkeypatch)
    monkeypatch.setenv("ECHOCONFIGPATH", str(tmp_path / "nope.yaml"))
    cfg = load_config()
    assert cfg.sidecar_port == "4000"
    assert cfg.wait_seconds == 2.0
    assert cfg.run_seconds == 5.0
    assert cfg.exit_code == 0
    assert cfg.data_root_folder == "./echo-data/"


def test_load_from_file(monkeypatch, tmp_path):
    _clear_overrides(monkeypatch)
    cfg_path = tmp_path / "EchoConfig.yaml"
    cfg_path.write_text(
        textwrap.dedent(
            """\
            SidecarPort: "4242"
            DataRootFolder: "/var/echo"
            WaitSeconds: 10
            RunSeconds: 20
            ExitCode: 7
            """
        )
    )
    monkeypatch.setenv("ECHOCONFIGPATH", str(cfg_path))
    cfg = load_config()
    assert cfg.sidecar_port == "4242"
    assert cfg.data_root_folder == "/var/echo"
    assert cfg.wait_seconds == 10.0
    assert cfg.run_seconds == 20.0
    assert cfg.exit_code == 7


def test_env_overrides(monkeypatch, tmp_path):
    monkeypatch.setenv("ECHOCONFIGPATH", str(tmp_path / "nope.yaml"))
    monkeypatch.setenv("SIDECARPORT", "9999")
    monkeypatch.setenv("ECHO_WAIT_SECONDS", "1")
    monkeypatch.setenv("ECHO_RUN_SECONDS", "2")
    monkeypatch.setenv("ECHO_EXIT_CODE", "3")
    cfg = load_config()
    assert cfg.sidecar_port == "9999"
    assert cfg.wait_seconds == 1.0
    assert cfg.run_seconds == 2.0
    assert cfg.exit_code == 3


def test_env_overrides_file(monkeypatch, tmp_path):
    cfg_path = tmp_path / "EchoConfig.yaml"
    cfg_path.write_text('SidecarPort: "1111"\nWaitSeconds: 9\n')
    monkeypatch.setenv("ECHOCONFIGPATH", str(cfg_path))
    monkeypatch.setenv("SIDECARPORT", "2222")
    cfg = load_config()
    # env wins over file
    assert cfg.sidecar_port == "2222"
    # file value preserved where no env override
    assert cfg.wait_seconds == 9.0
