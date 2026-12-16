"""Synthetic guest namespaces, with no runtime fixture flags in production."""
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = (ROOT / "es_disk_collect.sh").read_text()
FIRST = "100 0 2048 200 200 0 4096 500 3 100 500"
LAST = "110 0 4096 230 205 0 8192 550 0 600 1500 0 0 0 0 0 0"
MOUNT = "20 1 8:1 / / rw - ext4 /dev/sda1 rw\n21 1 253:0 / /es rw - xfs /dev/vg/es rw"


class Passive(unittest.TestCase):
    def write(self, path, value):
        file = self.root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(value + "\n")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.write("proc/self/mountinfo", MOUNT)
        self.write("proc/meminfo","Dirty: 300 kB\nWriteback: 12 kB\nNotAllowed: 55 kB")
        self.write("proc/pressure/io", "some avg10=1.25 avg60=0.5")
        self.write("sys/class/dmi/id/sys_vendor", "VMware, Inc.")
        self.write("sys/dev/block/253:0/uevent", "DEVNAME=dm-0\nSECRET=private")
        self.write("sys/dev/block/253:0/slaves/sda/dev", "8:0")
        self.write("sys/dev/block/8:0/uevent", "DEVNAME=sda")
        self.write("sys/dev/block/253:0/queue/nr_requests", "64")

    def probe(self, *args, rc=0, last=LAST, seq="10", clock="125.00", between=":"):
        self.write("proc/uptime","120.00 0.00")
        self.write("proc/stat", "cpu 100 0 0 100 0 0 0 0 0 0")
        self.write("sys/dev/block/253:0/stat",FIRST)
        self.write("sys/dev/block/253:0/diskseq","10")
        text = SCRIPT.replace("/proc/", "./proc/").replace("/sys/", "./sys/")
        text = text.replace('/bin/sleep "$interval"', """{
          echo '%s' > ./sys/dev/block/253:0/stat
          echo '%s' > ./sys/dev/block/253:0/diskseq
          echo '%s 0' > ./proc/uptime
          echo 'cpu 150 0 0 130 10 0 0 10 0 0' > ./proc/stat
        }""" % (last, seq, clock))
        text = text.replace("} || fail 4 'E_SLEEP", between+"\n} || fail 4 'E_SLEEP")
        self.write("test.sh", text)
        result = subprocess.run(["/bin/bash", "-p", "test.sh", *args], cwd=self.root,
                                env={"ES_API_KEY": "secret", "ES_PATH_CONF": "/not-used"},
                                stdin=subprocess.DEVNULL, text=True, capture_output=True, timeout=3)
        output = result.stdout + result.stderr
        self.assertEqual(rc, result.returncode, output)
        for private in ["secret", "private", "/dev/vg/es", "VMware, Inc."]:
            self.assertNotIn(private, output)
        return output

    def test_default_guest(self):
        out = self.probe("--hci")
        for key in ("platform_hint=vmware", "backend=unverified", "psi_io_some_avg10_pct=1.25",
                    "psi_memory_some_avg10_pct=unknown", "disk=unselected","guest_Dirty_KiB=300","guest_Writeback_KiB=12"):
            self.assertIn(key, out)

    def test_hci_hints(self):
        for vendor, hint in [("Nutanix","nutanix"),("QEMU","kvm_family"),("private","unknown")]:
            self.write("sys/class/dmi/id/sys_vendor",vendor)
            out = self.probe("--hci")
            self.assertIn("platform_hint="+hint,out)
            self.assertNotIn("NotAllowed",out)
            self.assertIn("backend=unverified",out)

    def test_lvm(self):
        out = self.probe("-p", "/es/data")
        for key in ("name=dm-0", "nr_requests=64", "layer=8:0 parent=253:0", "latency=unknown"):
            self.assertIn(key, out)
        self.assertNotIn("sample=2", out)

    def test_mount_resolution(self):
        self.write("proc/self/mountinfo", MOUNT + r"""
22 1 253:0 / /data\040set rw - ext4 source rw""")
        self.assertIn("target=253:0", self.probe("-p", "/data set/a"))
        self.assertIn("E_ROOT_FALLBACK", self.probe("-p", "/es2", rc=3))
        self.write("proc/self/mountinfo", MOUNT + "\n23 1 8:1 / /es rw - ext4 source rw")
        self.assertIn("E_MOUNT", self.probe("-p", "/es", rc=3))

    def test_unsupported(self):
        for fs in ("nfs4", "overlay", "autofs", "btrfs"):
            self.write("proc/self/mountinfo", MOUNT.replace("xfs", fs))
            self.assertIn("E_FILESYSTEM", self.probe("-p", "/es/data", rc=3))

    def test_limits(self):
        self.write("proc/self/mountinfo", (MOUNT+"\n")*600)
        self.assertIn("E_MOUNT", self.probe("-p", "/es/data", rc=3))
        self.assertIn("E_DEVICE_MISSING", self.probe("--device", "9:1", rc=3))

    def test_delta(self):
        out = self.probe("--device", "253:0", "--interval", "5")
        for key in ("read_iops=2.00", "write_iops=1.00", "read_await_ms=3.000",
                    "write_await_ms=10.000", "avg_queue=0.200", "busy_pct=10.00",
                    "guest_steal_pct=10.00", "read_MiB_s=0.200", "write_MiB_s=0.400"):
            self.assertIn(key, out)

    def test_bad_counters(self):
        args = ("--device", "253:0", "--interval", "5")
        for params in ({"last":"0 "*11}, {"last":"broken"}, {"seq":"11"}, {"clock":"119.00"}):
            self.assertNotIn("read_iops=", self.probe(*args, rc=4, **params))
        self.assertIn("read_await_ms=unknown", self.probe(*args,last=FIRST))

    def test_guest_to_html(self):
        from es_disk_report import read_guest, render
        (self.root/"sys/dev/block/8:0/tree/target/disk").mkdir(parents=True)
        (self.root/"sys/dev/block/8:0/device").symlink_to("tree/target/disk")
        self.write("sys/dev/block/8:0/tree/scsi_host/host0/proc_name","vmw_pvscsi")
        for args,mode in [((),"guest"),(("-p","/es"),"snapshot"),(("-p","/es","--interval","5"),"interval")]:
            output=self.probe(*args)
            (self.root/"saved").write_text(output)
            guest=read_guest(self.root/"saved")
            self.assertEqual(guest["mode"],mode)
            html=render({"nodes":[], "guest":guest},"ko")
            if mode=="interval":
                self.assertIn("vmw_pvscsi",html)
                self.assertEqual(guest["metrics"]["write_await_ms"],10)
                self.assertEqual(guest["confidence"],"low")
            for invalid in (output.split("complete=")[0], output+output, output.replace("vmware","<script>")):
                (self.root/"saved").write_text(invalid)
                with self.assertRaises(ValueError):
                    read_guest(self.root/"saved")

    def test_guest_comparison(self):
        from es_disk_report import read_guest, render, compare_guest
        import re
        def export(start,last):
            raw=self.probe("--device","253:0","--interval","5",last=last)
            raw=re.sub(r"sample_epoch_s=[0-9]+\n","",raw)
            for i in (1,2):
                raw=raw.replace("sample="+str(i),f"sample_epoch_s={start+5*(i-1)}\nsample={i}")
            self.write("saved",raw.strip())
            return read_guest(self.root/"saved")
        old=export(100,FIRST)
        new=export(200,LAST)
        diff=compare_guest(new,old,True)
        self.assertIsNone(diff["metrics"]["write_await_ms"]["delta"])
        self.assertEqual(diff["metrics"]["read_iops"]["delta"],2)
        self.assertEqual(diff["evidence"],"unknown")
        html=render({"nodes":[],"guest":new,"guest_comparison":diff},"en")
        self.assertIn("Guest interval comparison",html)
        self.assertIn("Guest to backing devices",html)
        with self.assertRaises(ValueError):
            compare_guest(new,old,False)
        for invalid in (new,dict(old,interval_s=10),dict(old,layers=old["layers"][:1]),
                        dict(old,epoch_s=[]),dict(old,platform_hint="different")):
            with self.assertRaises(ValueError):
                compare_guest(new,invalid,True)

    def test_tampered_metrics(self):
        from es_disk_report import read_guest
        raw=self.probe("--device","253:0","--interval","5")
        for original,edited in (("read_iops=2.00","read_iops=999"),
                                ("write_await_ms=10.000","write_await_ms=unknown"),
                                ("parent=253:0","parent=8:1")):
            self.write("saved",raw.replace(original,edited).strip())
            with self.assertRaises(ValueError):
                read_guest(self.root/"saved")

    def test_mount_and_topology_drift(self):
        for action in ("echo '22 1 253:0 / /es rw - xfs src rw' > proc/self/mountinfo",
                       "echo '22 1 8:1 / /es rw - xfs src rw' > proc/self/mountinfo",
                       "echo '8:2' > sys/dev/block/253:0/slaves/sda/dev",
                       "echo '11' > sys/dev/block/8:0/diskseq"):
            with self.subTest(action=action):
                self.setUp()
                result=self.probe("-p","/es/data","--interval","5",between=action,rc=4)
                self.assertNotIn("read_iops=",result)

    def test_interval_mismatch(self):
        for clock in ("120.01","140.00"):
            self.assertIn("E_CLOCK",self.probe("--device","253:0","--interval","5",clock=clock,rc=4))

    def test_reject_options(self):
        for args in (("-o","/tmp"),("--es-url","http://localhost"),("--smart",),("-p",),
                     ("--device","../dev"),("-p","/es/../tmp"),("--interval","1"),("--lab-only",)):
            self.probe(*args,rc=2)

    def test_cluster_guard(self):
        p = subprocess.run(["/bin/bash", str(ROOT / "es_cluster_probe.sh"), "--deep"], cwd=self.root,
                           capture_output=True, timeout=2)
        self.assertEqual(2, p.returncode)
        self.assertIn(b"--lab-only", p.stderr)

    def test_legacy_guard(self):
        p = subprocess.run(["/bin/bash", str(ROOT / "es_disk_bundle.sh")], cwd=self.root,
                           capture_output=True, timeout=2)
        self.assertEqual(2, p.returncode)


if __name__ == "__main__":
    unittest.main()
