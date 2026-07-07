"""
In-memory pod store with disk persistence and a simulated SLURM-style
lifecycle for the Echo interLink plugin.

Mirrors the docker/slurm plugins:

  * pod -> job mapping (jid), like Slurm's ``h.JIDs``;
  * a time-based state machine standing in for ``squeue``/``docker ps``,
    advanced on each ``/status`` call from the persisted ``created_at``;
  * a per-pod directory under ``DataRootFolder`` containing a
    ``slurm-<jid>.out`` job output file (a synthetic SLURM preamble + the
    pod manifest + lifecycle lines), like Slurm's shared-FS layout;
  * ``state.json`` persisted atomically so the lifecycle survives restarts.

Single-sidecar/single-process by design (hot in-memory copy + JSON file),
matching the operational model of the sibling plugins.

A clock callable (``now``) is injectable so the state-machine transitions can
be exercised deterministically in tests without sleeping.
"""

from __future__ import annotations

import json
import os
import shutil
import threading
import time
from datetime import datetime, timezone
from typing import Callable, Dict, List, Optional

import interlink

from .config import EchoConfig

_TS_FMT = "%Y-%m-%dT%H:%M:%SZ"


def _iso(ts: Optional[float]) -> Optional[str]:
    if ts is None:
        return None
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime(_TS_FMT)


def _parse_iso(line: str) -> Optional[datetime]:
    """Parse a leading ISO-8601 timestamp from a log line, if present."""
    head = line.split(" ", 1)[0]
    try:
        return datetime.strptime(head, _TS_FMT).replace(tzinfo=timezone.utc)
    except (ValueError, TypeError):
        return None


class PodStore:
    """Tracks pods, drives the simulated lifecycle, and persists to disk."""

    def __init__(self, cfg: EchoConfig, now: Callable[[], float] = time.time):
        self._cfg = cfg
        self._now = now
        self._lock = threading.RLock()
        self._pods: Dict[str, dict] = {}
        self._next_jid = 1
        self._data_root = cfg.data_root_folder
        os.makedirs(self._data_root, exist_ok=True)
        self._state_path = os.path.join(self._data_root, "state.json")
        self._load()

    # ------------------------------------------------------------------ #
    # Persistence
    # ------------------------------------------------------------------ #
    def _load(self) -> None:
        if not os.path.isfile(self._state_path):
            return
        try:
            with open(self._state_path) as fh:
                data = json.load(fh)
        except (json.JSONDecodeError, OSError):
            return
        self._pods = {e["uid"]: e for e in data.get("pods", [])}
        self._next_jid = data.get("next_jid", 1)

    def _save(self) -> None:
        tmp = self._state_path + ".tmp"
        with open(tmp, "w") as fh:
            json.dump(
                {"next_jid": self._next_jid, "pods": list(self._pods.values())},
                fh,
                indent=2,
            )
        os.replace(tmp, self._state_path)

    # ------------------------------------------------------------------ #
    # Paths
    # ------------------------------------------------------------------ #
    def _pod_dir(self, entry: dict) -> str:
        return os.path.join(self._data_root, f"{entry['namespace']}-{entry['uid']}")

    def _out_file(self, entry: dict) -> str:
        return os.path.join(self._pod_dir(entry), f"slurm-{entry['jid']}.out")

    # ------------------------------------------------------------------ #
    # Job output file (synthetic SLURM-style)
    # ------------------------------------------------------------------ #
    def _write_job_output(self, entry: dict, pod: interlink.Pod) -> None:
        pod_dir = self._pod_dir(entry)
        os.makedirs(pod_dir, exist_ok=True)
        manifest = json.dumps(pod.model_dump(by_alias=True), indent=2, default=str)
        header = (
            "=" * 80 + "\n"
            f"               SLURM JOB {entry['jid']} (echo-plugin simulation)\n"
            "=" * 80 + "\n"
            f"Job ID:        {entry['jid']}\n"
            f"Partition:     echo\n"
            f"Submitted at:  {_iso(entry['created_at'])}\n"
            f"Working dir:   {pod_dir}\n"
            f"Namespace:     {entry['namespace']}\n"
            f"Pod:           {entry['name']} (uid={entry['uid']})\n"
            f"Command:       /bin/bash jobScript.sh\n"
            "-" * 80 + "\n"
            "Pod manifest:\n"
            f"{manifest}\n"
            "-" * 80 + "\n"
        )
        body = header + f"{_iso(entry['created_at'])} == state: PENDING ==\n"
        with open(self._out_file(entry), "w") as fh:
            fh.write(body)

    def _append_lifecycle(self, entry: dict, line: str) -> None:
        path = self._out_file(entry)
        if os.path.isfile(path):
            with open(path, "a") as fh:
                fh.write(line)

    # ------------------------------------------------------------------ #
    # State machine
    # ------------------------------------------------------------------ #
    def _state_for(self, entry: dict, now: float):
        """Return (phase, exit_code) for an entry at time ``now``."""
        elapsed = now - entry["created_at"]
        wait = self._cfg.wait_seconds
        run = self._cfg.run_seconds
        if elapsed < wait:
            return "waiting", None
        if elapsed < wait + run:
            return "running", None
        return "terminated", self._cfg.exit_code

    def _container_state(
        self, phase: str, exit_code: Optional[int], entry: dict
    ) -> interlink.ContainerStates:
        if phase == "running":
            return interlink.ContainerStates(
                running=interlink.StateRunning(started_at=_iso(entry["started_at"]))
            )
        if phase == "terminated":
            reason = "Completed" if exit_code == 0 else "Failed"
            return interlink.ContainerStates(
                terminated=interlink.StateTerminated(
                    exit_code=exit_code if exit_code is not None else 0,
                    reason=reason,
                )
            )
        return interlink.ContainerStates(
            waiting=interlink.StateWaiting(
                reason="Pod accepted by echo plugin",
                message="Pod handled by echo plugin - simulated backend",
            )
        )

    # ------------------------------------------------------------------ #
    # Public API
    # ------------------------------------------------------------------ #
    def create(self, pod: interlink.Pod, now: Optional[float] = None) -> str:
        """Register a pod, write its job output file, and return its jid."""
        ts = self._now() if now is None else now
        req = pod.pod
        uid = req.metadata.uid or "unknown-uid"
        with self._lock:
            if uid in self._pods:
                return self._pods[uid]["jid"]
            jid = f"echo-{self._next_jid}"
            self._next_jid += 1
            entry = {
                "uid": uid,
                "name": req.metadata.name or "unknown",
                "namespace": req.metadata.namespace or "default",
                "jid": jid,
                "created_at": ts,
                "started_at": None,
                "finished_at": None,
                "containers": [c.name for c in req.spec.containers],
            }
            self._pods[uid] = entry
            self._write_job_output(entry, pod)
            self._save()
            return jid

    def status(
        self, req: interlink.PodRequest, now: Optional[float] = None
    ) -> interlink.PodStatus:
        """Advance and return the pod status at time ``now``."""
        ts = self._now() if now is None else now
        uid = req.metadata.uid or "unknown-uid"
        with self._lock:
            entry = self._pods.get(uid)
            if entry is None:
                # Unknown/deleted pod: empty-state fallback (like Slurm), not 404
                return interlink.PodStatus(
                    name=req.metadata.name or "unknown",
                    uid=uid,
                    jid=None,
                    namespace=req.metadata.namespace or "default",
                    containers=[
                        interlink.ContainerStatus(
                            name=c.name,
                            state=interlink.ContainerStates(
                                waiting=interlink.StateWaiting(
                                    reason="Pod not known to echo plugin",
                                    message="No record of this pod in the echo store",
                                )
                            ),
                        )
                        for c in req.spec.containers
                    ],
                )

            phase, exit_code = self._state_for(entry, ts)

            # Record transitions + append lifecycle lines to the job output
            if phase == "running" and entry["started_at"] is None:
                entry["started_at"] = ts
                self._append_lifecycle(entry, f"{_iso(ts)} == state: RUNNING ==\n")
            elif phase == "terminated" and entry["finished_at"] is None:
                entry["finished_at"] = ts
                label = "COMPLETED" if exit_code == 0 else "FAILED"
                self._append_lifecycle(
                    entry, f"{_iso(ts)} == state: {label} (exit {exit_code}) ==\n"
                )

            state = self._container_state(phase, exit_code, entry)
            self._save()
            return interlink.PodStatus(
                name=entry["name"],
                uid=uid,
                jid=entry["jid"],
                namespace=entry["namespace"],
                containers=[
                    interlink.ContainerStatus(name=cname, state=state)
                    for cname in entry["containers"]
                ],
            )

    def delete(self, req: interlink.PodRequest) -> None:
        """Remove a pod's store entry and on-disk directory (like scancel)."""
        uid = req.metadata.uid or "unknown-uid"
        with self._lock:
            entry = self._pods.pop(uid, None)
            if entry is not None:
                shutil.rmtree(self._pod_dir(entry), ignore_errors=True)
                self._save()

    def get_logs(self, req: interlink.LogRequest) -> bytes:
        """Return the pod's job output, sliced per the request options."""
        with self._lock:
            entry = self._pods.get(req.pod_uid)
            if entry is None:
                return (
                    f"No logs available for pod {req.pod_uid}. Pod not found.\n"
                ).encode()
            path = self._out_file(entry)
            if not os.path.isfile(path):
                return b""
            with open(path, "rb") as fh:
                output = fh.read()

        text = output.decode("utf-8", errors="replace")
        opts = req.opts

        # Tail: last N lines (mirrors docker/slurm GetLogs tail handling)
        if opts.tail:
            lines = text.split("\n")
            if opts.tail < len(lines):
                lines = lines[-opts.tail:]
            text = "\n".join(lines)

        # LimitBytes: last N bytes (mirrors docker/slurm GetLogs limit handling)
        elif opts.limit_bytes:
            encoded = text.encode("utf-8")
            if opts.limit_bytes < len(encoded):
                text = encoded[-opts.limit_bytes:].decode("utf-8", errors="replace")

        # Since filtering on lines carrying a leading ISO timestamp
        if opts.since_seconds or opts.since_time:
            text = self._filter_since(text, opts)

        return text.encode("utf-8")

    def _filter_since(self, text: str, opts) -> str:
        now = datetime.now(timezone.utc)
        kept: List[str] = []
        for line in text.split("\n"):
            ts = _parse_iso(line)
            if ts is None:
                # Lines without a parseable timestamp are always kept
                kept.append(line)
                continue
            if opts.since_seconds:
                if (now - ts).total_seconds() <= opts.since_seconds:
                    kept.append(line)
            elif opts.since_time:
                if ts >= opts.since_time:
                    kept.append(line)
        return "\n".join(kept)

    # ------------------------------------------------------------------ #
    # Test helpers
    # ------------------------------------------------------------------ #
    def reload(self) -> "PodStore":
        """Re-read ``state.json`` from disk (used to verify persistence)."""
        self._load()
        return self
