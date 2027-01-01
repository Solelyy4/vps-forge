"""Ujian untuk vpsforge. Jalankan: python -m unittest discover -s tests -v"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from vpsforge import catalog
from vpsforge.cloudinit import build_client_conf, build_cloud_config, build_wireguard_conf
from vpsforge.deploy import build_bundle, validate_cloud_config
from vpsforge.keys import generate_keypair, write_keypair
from vpsforge.net import IPPlan, gen_wg_key, pub_from_priv


class TestCatalog(unittest.TestCase):
    def test_required_providers_present(self):
        ids = {p.id for p in catalog.PROVIDERS}
        for must in ("oracle", "gcp", "aws", "azure", "ghstudent", "github-codespaces"):
            self.assertIn(must, ids)

    def test_oracle_specs(self):
        p = catalog.provider_by_id("oracle")
        joined = " ".join(p.specs)
        self.assertIn("12 GB", joined)
        self.assertIn("A1", joined)
        self.assertIn("200 GB", joined)

    def test_render_md(self):
        md = catalog.render_catalog_md()
        self.assertIn("Oracle Cloud Infrastructure - Always Free", md)
        self.assertIn("https://www.oracle.com/cloud/free/", md)
        self.assertIn("2027-01-01", md)


class TestKeys(unittest.TestCase):
    def test_generate_and_format(self):
        kp = generate_keypair("unit-test")
        self.assertTrue(kp.private_openssh.startswith("-----BEGIN OPENSSH PRIVATE KEY-----"))
        self.assertTrue(kp.private_openssh.strip().endswith("-----END OPENSSH PRIVATE KEY-----"))
        self.assertTrue(kp.public_openssh.startswith("ssh-ed25519 AAAA"))
        self.assertTrue(kp.public_openssh.endswith(" unit-test"))
        self.assertTrue(kp.fingerprint.startswith("SHA256:"))

    def test_unique(self):
        a = generate_keypair("a")
        b = generate_keypair("a")
        self.assertNotEqual(a.public_openssh, b.public_openssh)

    def test_write_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            res = write_keypair(d, "id_ed25519", "x")
            self.assertTrue(os.path.exists(res["private_key"]))
            with self.assertRaises(FileExistsError):
                write_keypair(d, "id_ed25519", "x")
            res2 = write_keypair(d, "id_ed25519", "x", overwrite=True)
            self.assertNotEqual(res["public_openssh"], res2["public_openssh"])


class TestNet(unittest.TestCase):
    def test_wg_keypair(self):
        k = gen_wg_key()
        self.assertEqual(len(k.private), 44)
        self.assertEqual(pub_from_priv(k.private), k.public)

    def test_ip_plan(self):
        plan = IPPlan("10.66.66.0/24", "10.66.66.1")
        ips = plan.clients(3)
        self.assertEqual(ips, ["10.66.66.2", "10.66.66.3", "10.66.66.4"])

    def test_ip_plan_invalid(self):
        with self.assertRaises(ValueError):
            IPPlan("10.66.66.0/24", "192.168.1.1")


class TestCloudInit(unittest.TestCase):
    def test_requires_ssh_key(self):
        with self.assertRaises(ValueError):
            build_cloud_config([])

    def test_basic_structure(self):
        kp = generate_keypair("t")
        text = build_cloud_config(
            [kp.public_openssh], hostname="demo", username="ubuntu",
            wireguard=None, ttyd=False, code_server=False,
        )
        self.assertTrue(text.startswith("#cloud-config\n"))
        self.assertIn("hostname: demo", text)
        self.assertIn("disable_root: true", text)
        self.assertIn("ssh_pwauth: false", text)
        self.assertIn("ufw --force enable", text)
        self.assertIn("AllowUsers ubuntu", text)
        # tiada yaml rosak - validate YAML
        import yaml
        data = yaml.safe_load(text)
        self.assertEqual(data["hostname"], "demo")
        self.assertIsNone(data.get("wireguard"))

    def test_wireguard_embedded(self):
        kp = generate_keypair("t")
        sk = gen_wg_key()
        ck = gen_wg_key()
        wg = {
            "private_key": sk.private,
            "public_key": sk.public,
            "address": "10.66.66.1/24",
            "listen_port": 51820,
            "peers": [{"name": "c1", "public_key": ck.public, "preshared_key": "x" * 44,
                         "allowed_ips": "10.66.66.2/32"}],
        }
        text = build_cloud_config([kp.public_openssh], wireguard=wg)
        self.assertIn("/etc/wireguard/wg0.conf", text)
        self.assertIn(f"PublicKey = {ck.public}", text)
        self.assertIn("systemctl enable wg-quick@wg0", text)
        self.assertIn("ufw allow 51820/udp", text)
        import yaml
        data = yaml.safe_load(text)
        wgfile = [f for f in data["write_files"] if f["path"] == "/etc/wireguard/wg0.conf"][0]
        self.assertEqual(wgfile["permissions"], "0600")
        self.assertIn("PrivateKey = " + sk.private, wgfile["content"])

    def test_ttyd_random_password(self):
        kp = generate_keypair("t")
        a = build_cloud_config([kp.public_openssh], ttyd=True, ttyd_password="abc123")
        b = build_cloud_config([kp.public_openssh], ttyd=True, ttyd_password="zzz999")
        self.assertIn("admin:abc123", a)
        self.assertIn("admin:zzz999", b)
        self.assertIn("ttyd.service", a)

    def test_client_conf(self):
        conf = build_client_conf(
            private_key="PRIV", address="10.66.66.2/32", server_public_key="SRV",
            endpoint="1.2.3.4:51820", preshared_key="PSK",
        )
        self.assertIn("PrivateKey = PRIV", conf)
        self.assertIn("Address = 10.66.66.2/32", conf)
        self.assertIn("Endpoint = 1.2.3.4:51820", conf)
        self.assertIn("PresharedKey = PSK", conf)
        self.assertIn("PersistentKeepalive = 25", conf)

    def test_wireguard_conf_default_iface(self):
        conf = build_wireguard_conf({"private_key": "K", "peers": []})
        self.assertIn("MASQUERADE", conf)
        self.assertIn("ip route show default", conf)

    def test_production_profile(self):
        kp = generate_keypair("t")
        text = build_cloud_config([kp.public_openssh], production=True)
        import yaml
        data = yaml.safe_load(text)
        paths = {f["path"] for f in data["write_files"]}
        for must in (
            "/etc/sysctl.d/99-vpsforge.conf",
            "/etc/docker/daemon.json",
            "/etc/fail2ban/jail.d/vpsforge.local",
            "/etc/apt/apt.conf.d/51vpsforge-unattended",
            "/usr/local/bin/vpsforge-healthcheck",
            "/etc/systemd/system/vpsforge-healthcheck.service",
            "/etc/systemd/system/vpsforge-healthcheck.timer",
            "/etc/logrotate.d/vpsforge",
            "/usr/local/bin/vpsforge-keepalive",
            "/etc/systemd/system/vpsforge-keepalive.service",
        ):
            self.assertIn(must, paths, must)
        self.assertIn("net.ipv4.tcp_congestion_control = bbr", text)
        self.assertIn('"live-restore": true', text)
        self.assertIn("systemctl enable --now vpsforge-healthcheck.timer", text)
        self.assertIn("systemctl enable --now vpsforge-keepalive.service", text)

    def test_production_disabled(self):
        kp = generate_keypair("t")
        text = build_cloud_config([kp.public_openssh], production=False)
        self.assertNotIn("/usr/local/bin/vpsforge-keepalive", text)
        self.assertNotIn("fail2ban", text)
        self.assertNotIn("net.ipv4.tcp_congestion_control", text)

    def test_keepalive_disabled_but_production_on(self):
        kp = generate_keypair("t")
        text = build_cloud_config([kp.public_openssh], production=True, keepalive=False)
        self.assertNotIn("/usr/local/bin/vpsforge-keepalive", text)
        self.assertIn("/etc/sysctl.d/99-vpsforge.conf", text)

    def test_healthcheck_auto_recovery(self):
        kp = generate_keypair("t")
        text = build_cloud_config([kp.public_openssh], production=True, keepalive=True)
        import yaml
        d = yaml.safe_load(text)
        hc = [f for f in d["write_files"]
              if f["path"] == "/usr/local/bin/vpsforge-healthcheck"][0]["content"]
        self.assertIn("RECOVERY_LOG=/var/log/vpsforge-recovery.log", hc)
        self.assertIn("wg-quick@wg0 docker fail2ban unattended-upgrades ssh", hc)
        self.assertIn("systemctl restart", hc)
        self.assertIn("hold.py", hc)
        # tanpa keepalive, tiada rujukan hold.py
        text2 = build_cloud_config([kp.public_openssh], production=True, keepalive=False)
        d2 = yaml.safe_load(text2)
        hc2 = [f for f in d2["write_files"]
               if f["path"] == "/usr/local/bin/vpsforge-healthcheck"][0]["content"]
        self.assertNotIn("hold.py", hc2)
        self.assertIn("RECOVERY_LOG=/var/log/vpsforge-recovery.log", hc2)

    def test_keepalive_script_content(self):
        from vpsforge.cloudinit import keepalive_script
        s = keepalive_script(mem_mb=2048, cpu_target_pct=15.0, interval_s=30, backup_keep=5)
        self.assertIn("MEM_MB=2048", s)
        self.assertIn("CPU_TARGET=15.0", s)
        self.assertIn("INTERVAL=30", s)
        self.assertIn("BACKUP_KEEP=5", s)
        self.assertIn("hold.py", s)
        self.assertIn("/var/backups/vpsforge", s)
        self.assertIn("p95 CPU", s)
        # tiada perintah rangkaian keluar dalam skrip keepalive
        self.assertNotIn("curl ", s)
        self.assertNotIn("wget ", s)


class TestBundle(unittest.TestCase):
    def test_full_bundle(self):
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "bundle")
            s = build_bundle(
                out, provider_id="oracle", hostname="testvps", wireguard=True,
                wg_clients=2, ttyd=True, code_server=True, validate=False,
            )
            p = Path(out)
            for f in ("cloud-config.yaml", "main.tf", "README.md", "manifest.json",
                      "keys/id_ed25519", "keys/id_ed25519.pub",
                      "wg/client-1.conf", "wg/client-2.conf"):
                self.assertTrue((p / f).exists(), f"hilang: {f}")
            self.assertTrue(s["cloud_init"]["ok"])
            self.assertTrue(s["ttyd"]["enabled"])
            self.assertTrue(s["code_server"]["enabled"])
            self.assertIn("myvps".replace("my", "test"), (p / "README.md").read_text(encoding="utf-8"))
            wg1 = (p / "wg/client-1.conf").read_text(encoding="utf-8")
            self.assertIn("REPLACE_ENDPOINT_IP:51820", wg1)
            # server conf mesti ada key public client-1 dan AllowedIPs /32 berasingan
            srv = s["wg_clients"][0]["public_key"]
            cc = (p / "cloud-config.yaml").read_text(encoding="utf-8")
            self.assertIn(srv, cc)
            self.assertIn("AllowedIPs = 10.66.66.2/32", cc)
            self.assertIn("AllowedIPs = 10.66.66.3/32", cc)
            self.assertNotIn("AllowedIPs = 10.66.66.0/24", cc)

    def test_endpoint_replacement(self):
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "bundle")
            build_bundle(out, endpoint="5.6.7.8:51820", validate=False)
            wg1 = (Path(out) / "wg/client-1.conf").read_text(encoding="utf-8")
            self.assertIn("Endpoint = 5.6.7.8:51820", wg1)

    def test_refuses_non_empty(self):
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "bundle")
            build_bundle(out, validate=False)
            with self.assertRaises(FileExistsError):
                build_bundle(out, validate=False)

    def test_validate_rejects_bad(self):
        self.assertFalse(validate_cloud_config("hello: world\n")["ok"])
        self.assertFalse(validate_cloud_config("#cloud-config\n: bad yaml: [")["ok"])
        ok = validate_cloud_config("#cloud-config\nhostname: x\nusers: []\n")
        self.assertTrue(ok["ok"])

    def test_validate_schema_unknown_key(self):
        schema = {"properties": {"hostname": {}, "users": {}, "runcmd": {}}}
        res = validate_cloud_config("#cloud-config\nhostname: x\nusers: []\nbogus_key: 1\n", schema)
        self.assertFalse(res["ok"])
        self.assertTrue(any("bogus_key" in e for e in res["errors"]))

    def test_validate_real_schema(self):
        schema = {
            "properties": {
                "hostname": {"type": "string"},
                "users": {"type": "array"},
                "runcmd": {"type": "array"},
            }
        }
        res = validate_cloud_config("#cloud-config\nhostname: x\nusers: []\nruncmd: []\n", schema)
        self.assertTrue(res["ok"], res["errors"])

    def test_manifest_has_production_and_keepalive(self):
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "bundle")
            s = build_bundle(out, provider_id="oracle", validate=False,
                              keepalive=True, keepalive_mb=1536, keepalive_cpu_pct=10.0)
            self.assertTrue(s["production"])
            self.assertTrue(s["keepalive"]["enabled"])
            self.assertEqual(s["keepalive"]["mem_mb"], 1536)
            self.assertEqual(s["keepalive"]["cpu_target_pct"], 10.0)
            m = json.loads((Path(out) / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(m["keepalive"]["mem_mb"], 1536)

    def test_manifest_keepalive_off(self):
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "bundle")
            s = build_bundle(out, provider_id="oracle", validate=False, keepalive=False)
            self.assertFalse(s["keepalive"]["enabled"])
            cc = (Path(out) / "cloud-config.yaml").read_text(encoding="utf-8")
            self.assertNotIn("vpsforge-keepalive", cc)


class TestOciHelpers(unittest.TestCase):
    def test_capacity_error_detection(self):
        from vpsforge import oci
        class E(Exception):
            pass
        self.assertTrue(oci.is_capacity_error(E("Out of host capacity.")))
        self.assertTrue(oci.is_capacity_error(E("OutOfHostCapacity")))
        self.assertFalse(oci.is_capacity_error(E("TooManyRequests")))
        self.assertFalse(oci.is_capacity_error(E("NotAuthenticated")))

    def test_classify_launch_error(self):
        from vpsforge import oci
        class E(Exception):
            pass
        self.assertEqual(oci.classify_launch_error(E("Out of host capacity.")), "capacity")
        self.assertEqual(oci.classify_launch_error(E("TooManyRequests")), "rate_limit")
        self.assertEqual(oci.classify_launch_error(E("Connection aborted: 10053")), "transient")
        self.assertEqual(oci.classify_launch_error(E("Read timed out")), "transient")
        self.assertEqual(oci.classify_launch_error(E("NotAuthenticated")), "fatal")
        self.assertEqual(oci.classify_launch_error(E("NotAuthorizedOrNotFound")), "fatal")
        class ReqErr(E):
            pass
        ReqErr.__name__ = "RequestException"
        self.assertEqual(oci.classify_launch_error(ReqErr("boom")), "transient")
        class SvcErr(E):
            status = 503
        self.assertEqual(oci.classify_launch_error(SvcErr("Service Unavailable")), "transient")
        class Svc429(E):
            status = 429
        self.assertEqual(oci.classify_launch_error(Svc429("slow down")), "rate_limit")

    def test_check_capacity_with_mock_sdk(self):
        from unittest import mock
        from vpsforge import oci

        class FakeShape:
            availability_status = "AVAILABLE"

        class FakeRep:
            shape_availabilities = [FakeShape()]

        class FakeDetails:
            def __init__(self, **kw):
                self.kw = kw

        class FakeModels:
            CapacityReportInstanceShapeConfig = staticmethod(lambda **kw: {"cfg": kw})
            CreateComputeCapacityReportDetails = FakeDetails
            CreateCapacityReportShapeAvailabilityDetails = staticmethod(lambda **kw: kw)

        class FakeCompute:
            def __init__(self, cfg):
                self.cfg = cfg

            def create_compute_capacity_report(self, details):
                assert details.kw["availability_domain"] == "AD1"
                return type("R", (), {"data": FakeRep()})()

        class FakeIdent:
            def __init__(self, cfg):
                pass

            def list_availability_domains(self, tenancy):
                return type("R", (), {"data": [type("A", (), {"name": "AD1"})()]})()

        fake_oci = type("FakeOci", (), {
            "core": type("Core", (), {"ComputeClient": FakeCompute,
                                       "models": FakeModels}),
            "identity": type("Ident", (), {"IdentityClient": FakeIdent}),
        })
        with mock.patch.object(oci, "_load_sdk", return_value=fake_oci):
            status = oci.check_capacity({"tenancy": "t"}, shape="VM.Standard.A1.Flex",
                                          ocpus=2, memory_in_gbs=12)
        self.assertEqual(status, "AVAILABLE")

        class FakeShapeNo:
            availability_status = "OUT_OF_HOST_CAPACITY"

        class FakeRepNo:
            shape_availabilities = [FakeShapeNo()]

        FakeCompute.create_compute_capacity_report = lambda self, details: type("R", (), {"data": FakeRepNo()})()
        with mock.patch.object(oci, "_load_sdk", return_value=fake_oci):
            status = oci.check_capacity({"tenancy": "t"}, shape="VM.Standard.A1.Flex",
                                          ocpus=1, memory_in_gbs=6)
        self.assertEqual(status, "OUT_OF_HOST_CAPACITY")

    def test_cli_has_oci_commands(self):
        from vpsforge.cli import build_parser
        p = build_parser()
        sub = [a for a in p._actions if getattr(a, "choices", None)]
        names = set(sub[0].choices.keys())
        for must in ("oci-overview", "oci-allow", "oci-launch", "oci-status",
                      "oci-action", "build", "validate", "plan", "endpoint", "catalog"):
            self.assertIn(must, names)


if __name__ == "__main__":
    unittest.main()
