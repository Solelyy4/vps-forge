"""Tunggu kapasiti OCI A1.Flex dan lancar VM secara automatik.

Menangani:
- 500 InternalError "Out of host capacity" -> tunggu + cuba semula (jitter)
- 429 TooManyRequests -> backoff lebih panjang
- Jika instance dengan nama sama sudah wujud (RUNNING/PROVISIONING) -> guna semula
- Simpan state JSON selepas berjaya/gagal

Contoh:
  python tools/oci_capacity_wait.py --name vpsforge-1 --ocpus 2 --memory-gbs 12 ^
      --ssh-pub bundle-oci/keys/id_ed25519.pub --cloud-config bundle-oci/cloud-config.yaml ^
      --max-seconds 3600 --state tools/oci_launch_state.json
"""

from __future__ import annotations

import argparse
import json
import os
import random
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from vpsforge import oci  # noqa: E402


def now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def write_state(path: Path, state: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(state, indent=2, ensure_ascii=False, default=str),
                   encoding="utf-8")
    os.replace(tmp, path)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", default="DEFAULT")
    ap.add_argument("--config", default=None)
    ap.add_argument("--name", default="vpsforge-1")
    ap.add_argument("--shape", default="VM.Standard.A1.Flex")
    ap.add_argument("--ocpus", type=int, default=2)
    ap.add_argument("--memory-gbs", type=int, default=12)
    ap.add_argument("--fallback-ocpus", type=int, default=1)
    ap.add_argument("--fallback-memory-gbs", type=int, default=6)
    ap.add_argument("--boot-gb", type=int, default=50)
    ap.add_argument("--ssh-pub", required=True)
    ap.add_argument("--cloud-config", required=True)
    ap.add_argument("--max-seconds", type=int, default=3600)
    ap.add_argument("--min-delay", type=float, default=20.0)
    ap.add_argument("--max-delay", type=float, default=90.0)
    ap.add_argument("--state", default="tools/oci_launch_state.json")
    ap.add_argument("--log", default="tools/oci_capacity_wait.log")
    ap.add_argument("--wait-running", action="store_true", default=True)
    ap.add_argument("--no-wait-running", dest="wait_running", action="store_false")
    ap.add_argument("--consent", action="store_true",
                    help="Wajib: sahkan VM dicipta di tenancy sebenar")
    args = ap.parse_args()

    if not args.consent:
        print("RALAT: perlu --consent untuk mencipta VM sebenar", file=sys.stderr)
        return 2

    state_path = Path(args.state)
    log_path = Path(args.log)
    log_path.parent.mkdir(parents=True, exist_ok=True)

    def log(msg: str) -> None:
        line = f"[{now_utc()}] {msg}"
        print(line, flush=True)
        with log_path.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")

    cfg = oci.load_config(profile=args.profile, config_file=args.config)
    pub_ssh = Path(args.ssh_pub).read_text(encoding="utf-8").strip()

    # 1) Jika sudah wujud instance dengan nama ini, guna semula
    existing = [i for i in oci.list_instances(cfg) if i["name"] == args.name
                and i["shape"] == args.shape]
    if existing:
        inst = existing[0]
        log(f"instance sedia ada: {inst['name']} id={inst['id']} state={inst['state']}")
        state = {"launched": inst, "reused": True, "time": now_utc()}
        if args.wait_running and inst["state"] != "RUNNING":
            try:
                running = oci.wait_for_running(cfg, inst["id"], timeout=900)
                state["running"] = running
                log(f"instance RUNNING ip={running.get('public_ip')}")
            except Exception as e:  # noqa: BLE001
                state["wait_error"] = f"{type(e).__name__}: {e}"
                log(f"RALAT tunggu RUNNING: {state['wait_error']}")
        elif inst["state"] == "RUNNING":
            inst["public_ip"] = oci.get_instance_ip(cfg, inst["id"])
            state["running"] = inst
        write_state(state_path, state)
        return 0

    # Senarai saiz yang dicuba: saiz utama dahulu, kemudian saiz fallback (jika ada)
    sizes = [(args.ocpus, args.memory_gbs)]
    if args.fallback_ocpus and args.fallback_memory_gbs > 0:
        sizes.append((args.fallback_ocpus, args.fallback_memory_gbs))

    start = time.monotonic()
    attempt = 0
    last_reason = ""
    delay = args.min_delay
    state = {
        "name": args.name,
        "shape": args.shape,
        "sizes": [{"ocpus": o, "memory_gbs": m} for o, m in sizes],
        "started_utc": now_utc(),
        "status": "trying",
        "attempts": 0,
        "last_reason": "",
    }
    write_state(state_path, state)

    while time.monotonic() - start < args.max_seconds:
        attempt += 1
        state["attempts"] = attempt
        state["last_attempt_utc"] = now_utc()
        # Rotate saiz setiap percubaan supaya kedua-dua saiz mendapat peluang
        ocpu, mem = sizes[(attempt - 1) % len(sizes)]
        # Semak laporan kapasiti rasmi dahulu (kurang panggilan launch -> kurang 429)
        cap_status = None
        cap_ok = False
        try:
            cap_status = oci.check_capacity(
                cfg, shape=args.shape, ocpus=ocpu, memory_in_gbs=mem,
            )
            cap_ok = True
        except Exception as e:  # noqa: BLE001
            kind = oci.classify_launch_error(e)
            if kind in ("capacity", "rate_limit", "transient"):
                log(f"semakan kapasiti gagal sementara ({type(e).__name__}), terus cuba launch")
            else:
                log(f"semakan kapasiti gagal ({type(e).__name__}: {str(e)[:120]}), terus cuba launch")
        state["last_capacity_status"] = cap_status
        # Setiap 10 percubaan, cuba launch terus walaupun laporan kata tiada (jaga-jaga).
        if cap_ok and cap_status and cap_status != "AVAILABLE" and (attempt % 10 != 0):
            last_reason = f"capacity_report:{cap_status}"
            state["last_reason"] = last_reason
            log(f"percubaan {attempt} ({ocpu} OCPU/{mem} GB): laporan kapasiti = {cap_status}")
            write_state(state_path, state)
            sleep_s = min(args.max_delay, max(args.min_delay, delay)) + random.uniform(0, 8)
            log(f"menunggu {sleep_s:.1f}s sebelum semakan seterusnya")
            time.sleep(sleep_s)
            delay = min(args.max_delay, delay * 1.15)
            continue
        try:
            res = oci.launch_instance(
                cfg,
                display_name=args.name,
                shape=args.shape,
                ocpus=ocpu,
                memory_in_gbs=mem,
                boot_volume_size_in_gbs=args.boot_gb,
                ssh_public_key=pub_ssh,
                cloud_config_path=args.cloud_config,
            )
            log(f"BERJAYA percubaan {attempt} ({ocpu} OCPU/{mem} GB): id={res['id']} state={res['state']}")
            state.update({"status": "launched", "launched": res,
                           "launched_ocpus": ocpu, "launched_memory_gbs": mem,
                           "time": now_utc()})
            write_state(state_path, state)
            if args.wait_running:
                try:
                    running = oci.wait_for_running(cfg, res["id"], timeout=900)
                    state["running"] = running
                    state["status"] = "running"
                    log(f"instance RUNNING ip={running.get('public_ip')}")
                except Exception as e:  # noqa: BLE001
                    state["wait_error"] = f"{type(e).__name__}: {e}"
                    log(f"RALAT tunggu RUNNING: {state['wait_error']}")
            state["finished_utc"] = now_utc()
            write_state(state_path, state)
            return 0
        except Exception as e:  # noqa: BLE001
            msg = str(e)
            kind = oci.classify_launch_error(e)
            if kind == "capacity":
                last_reason = "out_of_host_capacity"
                log(f"percubaan {attempt} ({ocpu} OCPU/{mem} GB): kapasiti tiada (500 Out of host capacity)")
            elif kind == "rate_limit":
                last_reason = "too_many_requests"
                log(f"percubaan {attempt} ({ocpu} OCPU/{mem} GB): 429 TooManyRequests - backoff")
                delay = min(args.max_delay * 2, max(delay, 45))
            elif kind == "transient":
                last_reason = f"transient:{type(e).__name__}"
                log(f"percubaan {attempt} ({ocpu} OCPU/{mem} GB): ralat sementara ({type(e).__name__}) - cuba semula")
            else:
                last_reason = f"{type(e).__name__}: {msg[:300]}"
                log(f"percubaan {attempt} ({ocpu} OCPU/{mem} GB): RALAT muktamad: {last_reason}")
            state["last_reason"] = last_reason
            state["last_error_kind"] = kind
            write_state(state_path, state)
            if kind == "fatal":
                # Ralat kebenaran/konfigurasi: berhenti dan lapor
                state["status"] = "error"
                state["finished_utc"] = now_utc()
                write_state(state_path, state)
                return 1
            # jitter delay
            sleep_s = min(args.max_delay, max(args.min_delay, delay)) + random.uniform(0, 8)
            log(f"menunggu {sleep_s:.1f}s sebelum percubaan seterusnya")
            time.sleep(sleep_s)
            delay = min(args.max_delay, delay * 1.25)

    state["status"] = "timeout"
    state["last_reason"] = last_reason
    state["finished_utc"] = now_utc()
    write_state(state_path, state)
    log(f"TEKAD MASA: {attempt} percubaan dalam {args.max_seconds}s, sebab terakhir: {last_reason}")
    return 3


if __name__ == "__main__":
    raise SystemExit(main())
