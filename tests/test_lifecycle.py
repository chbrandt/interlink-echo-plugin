import os

import interlink
from fastapi.testclient import TestClient

from interlink_echo_plugin import app
from interlink_echo_plugin.config import EchoConfig
from interlink_echo_plugin.store import PodStore


def _pod(uid="test-uid-1", name="test-pod", ns="default", containers=("c1",)):
    return interlink.Pod(
        pod=interlink.PodRequest(
            metadata=interlink.Metadata(name=name, namespace=ns, uid=uid),
            spec=interlink.PodSpec(
                containers=[
                    interlink.Container(name=n, image="nginx", tag="latest")
                    for n in containers
                ]
            ),
        ),
        container=[],
    )


def _req(uid="test-uid-1", name="test-pod", ns="default", containers=("c1",)):
    return interlink.PodRequest(
        metadata=interlink.Metadata(name=name, namespace=ns, uid=uid),
        spec=interlink.PodSpec(
            containers=[
                interlink.Container(name=n, image="nginx", tag="latest")
                for n in containers
            ]
        ),
    )


# --------------------------------------------------------------------------- #
# Integration: FastAPI TestClient (uses the module-level store)
# --------------------------------------------------------------------------- #
def test_create_status_waiting_getlogs_delete():
    client = TestClient(app)
    uid = "it-test-uid"
    pod = _pod(uid=uid, name="it-pod")
    req = _req(uid=uid, name="it-pod")

    # /create -> jid assigned
    r = client.post("/create", json=pod.model_dump(by_alias=True))
    assert r.status_code == 200
    created = r.json()
    assert created["PodUID"] == uid
    assert created["PodJID"].startswith("echo-")
    jid = created["PodJID"]

    # /status -> waiting (elapsed ~0), jid populated
    r = client.request("GET", "/status", json=[req.model_dump(by_alias=True)])
    assert r.status_code == 200
    st = r.json()[0]
    assert st["UID"] == uid
    assert st["JID"] == jid
    assert st["containers"][0]["state"]["waiting"] is not None

    # /getLogs -> slurm-<jid>.out containing the pod manifest
    logreq = interlink.LogRequest(
        namespace="default",
        pod_uid=uid,
        pod_name="it-pod",
        container_name="c1",
        opts=interlink.LogOpts(previous=False),
    )
    r = client.request("GET", "/getLogs", json=logreq.model_dump(by_alias=True))
    assert r.status_code == 200
    body = r.text
    assert "SLURM JOB" in body
    assert jid in body
    assert "Pod manifest:" in body
    assert uid in body

    # /delete -> cleared; subsequent /status shows unknown
    r = client.post("/delete", json=req.model_dump(by_alias=True))
    assert r.status_code == 200
    r = client.request("GET", "/status", json=[req.model_dump(by_alias=True)])
    st = r.json()[0]
    assert st["JID"] is None
    assert (
        st["containers"][0]["state"]["waiting"]["reason"]
        == "Pod not known to echo plugin"
    )


# --------------------------------------------------------------------------- #
# Unit: PodStore lifecycle (deterministic, injected clock)
# --------------------------------------------------------------------------- #
def test_lifecycle_transitions(tmp_path):
    cfg = EchoConfig(
        data_root_folder=str(tmp_path), wait_seconds=2, run_seconds=5, exit_code=0
    )
    t0 = 1000.0
    s = PodStore(cfg, now=lambda: t0)
    jid = s.create(_pod(uid="lc-uid"), now=t0)
    assert jid == "echo-1"

    # waiting before WaitSeconds
    st = s.status(_req(uid="lc-uid"), now=t0 + 1)
    assert st.containers[0].state.waiting is not None

    # running between WaitSeconds and WaitSeconds+RunSeconds
    st = s.status(_req(uid="lc-uid"), now=t0 + 3)
    assert st.containers[0].state.running is not None
    assert st.jid == "echo-1"

    # terminated after WaitSeconds+RunSeconds
    st = s.status(_req(uid="lc-uid"), now=t0 + 10)
    assert st.containers[0].state.terminated is not None
    assert st.containers[0].state.terminated.exit_code == 0
    assert st.containers[0].state.terminated.reason == "Completed"


def test_terminated_failed_exit_code(tmp_path):
    cfg = EchoConfig(
        data_root_folder=str(tmp_path), wait_seconds=1, run_seconds=1, exit_code=3
    )
    t0 = 1000.0
    s = PodStore(cfg, now=lambda: t0)
    s.create(_pod(uid="fail-uid"), now=t0)
    st = s.status(_req(uid="fail-uid"), now=t0 + 100)
    term = st.containers[0].state.terminated
    assert term is not None
    assert term.exit_code == 3
    assert term.reason == "Failed"


def test_persistence_survives_reload(tmp_path):
    cfg = EchoConfig(
        data_root_folder=str(tmp_path), wait_seconds=2, run_seconds=5, exit_code=0
    )
    t0 = 2000.0
    s = PodStore(cfg, now=lambda: t0)
    s.create(_pod(uid="p-uid"), now=t0)
    # advance to running so started_at is set + lifecycle line appended
    s.status(_req(uid="p-uid"), now=t0 + 3)

    # New store instance re-reads state.json from the same data root
    s2 = PodStore(cfg, now=lambda: t0 + 3)
    st = s2.status(_req(uid="p-uid"), now=t0 + 3)
    assert st.jid == "echo-1"
    assert st.containers[0].state.running is not None

    # job output file retained on disk, contains the manifest + RUNNING line
    entry = s2._pods["p-uid"]
    assert os.path.isfile(s2._out_file(entry))
    with open(s2._out_file(entry)) as fh:
        content = fh.read()
    assert "SLURM JOB" in content
    assert "RUNNING" in content
    assert "p-uid" in content


def test_getlogs_tail(tmp_path):
    cfg = EchoConfig(data_root_folder=str(tmp_path), wait_seconds=2, run_seconds=5)
    t0 = 3000.0
    s = PodStore(cfg, now=lambda: t0)
    s.create(_pod(uid="log-uid"), now=t0)
    s.status(_req(uid="log-uid"), now=t0 + 3)   # RUNNING line
    s.status(_req(uid="log-uid"), now=t0 + 10)  # COMPLETED line
    logreq = interlink.LogRequest(
        namespace="default",
        pod_uid="log-uid",
        pod_name="test-pod",
        container_name="c1",
        opts=interlink.LogOpts(previous=False, tail=2),
    )
    text = s.get_logs(logreq).decode()
    assert "COMPLETED" in text


def test_delete_clears_store(tmp_path):
    cfg = EchoConfig(data_root_folder=str(tmp_path))
    t0 = 4000.0
    s = PodStore(cfg, now=lambda: t0)
    s.create(_pod(uid="del-uid"), now=t0)
    s.delete(_req(uid="del-uid"))
    assert "del-uid" not in s._pods
    # store reports unknown after delete
    st = s.status(_req(uid="del-uid"), now=t0 + 1)
    assert st.jid is None
