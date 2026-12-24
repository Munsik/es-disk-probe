import unittest, json, tempfile
from pathlib import Path
from es_disk_offline import load
from unittest.mock import patch
from es_disk_offline import analyze, default_lang


def report(ts=100, available=10, capacity=100):
    return {"cluster_uuid":"a", "_nodes":{"failed":0}, "cluster_name":"secret", "nodes":{"private-node":{
        "fs":{"timestamp":ts, "total":{"total_in_bytes":capacity,"available_in_bytes":available},
              "io_stats":{"devices":[{"device_name":"private","read_operations":5}]}},
        "indices":{"merges":{"current":2}}, "thread_pool":{"write":{"queue":3}}}}}


class Offline(unittest.TestCase):
    def test_default_language_follows_locale(self):
        for env, system, expected in [({"LANG":"ko_KR.UTF-8"},None,"ko"),({"LANG":"en_US.UTF-8"},"Korean_Korea","en"),
                                      ({"LC_ALL":"C","LANG":"ko_KR.UTF-8"},None,"en"),({},"Korean_Korea","ko"),({},None,"en")]:
            with patch.dict("os.environ",env,clear=True), patch("locale.getlocale",return_value=(system,None)):
                self.assertEqual(default_lang(),expected)

    def test_no_identity(self):
        data=analyze(report())
        self.assertNotIn("secret",str(data))
        self.assertNotIn("private",str(data))
        self.assertEqual(data["nodes"][0]["devices"][0]["read_operations"],5)
        self.assertEqual(data["nodes"][0]["write_queue"],3)

    def test_compare(self):
        self.assertEqual(analyze(report(),report(80,30))["nodes"][0]["available_change_bytes"],-20)
        for old in [report(101),report(90,30,200),report(50,-1),report(100)]:
            self.assertIsNone(analyze(report(),old)["nodes"][0]["available_change_bytes"])

    def test_missing_and_cross_cluster(self):
        self.assertIsNone(analyze({"nodes":{"id":{}}})["nodes"][0]["available_pct"])
        with self.assertRaises(ValueError):
            analyze(report(),dict(report(),cluster_name="different"))

    def test_uuid_and_failures(self):
        for old in (dict(report(80),cluster_uuid="b"),dict(report(80),_nodes={"failed":1})):
            with self.assertRaises(ValueError):
                analyze(report(),old)
        for data in (dict(report(),_nodes={"failed":1}),dict(report(),cluster_uuid=None)):
            with self.assertRaises(ValueError):
                analyze(data,report(80))

    def test_non_stats(self):
        with tempfile.TemporaryDirectory() as root:
            p=Path(root)/'input.json'
            for node in ({"name":"not stats"},{"fs":{}},{"fs":{"total":{"total_in_bytes":"bad"}}}):
                p.write_text(json.dumps({"nodes":{"id":node}}))
                with self.assertRaises(ValueError):
                    load(p)

    def test_manual_confirmation_does_not_override_mismatch(self):
        now = report()
        old = report(80)
        old["cluster_uuid"] = "b"
        with self.assertRaises(ValueError):
            analyze(now,old,True)
        del old["cluster_uuid"]
        data = analyze(now,old,True)
        self.assertEqual(data["identity"],"operator_confirmed")
        self.assertEqual(data["nodes"][0]["confidence"],"medium")
        old["_nodes"]["total"]=2
        with self.assertRaises(ValueError):
            analyze(now,old,True)

    def test_cli_html_and_peer(self):
        import sys, subprocess
        cli = Path(__file__).resolve().parents[1] / "es_disk_offline.py"
        with tempfile.TemporaryDirectory() as root:
            p=Path(root)/"data.json"
            data=report()
            data["nodes"]["second"]=report(100,60)["nodes"]["private-node"]
            data["cluster_name"]="<script>not_public</script>"
            p.write_text(json.dumps(data))
            args=[sys.executable, "-B", str(cli), str(p), "--peer", "1"]
            out=json.loads(subprocess.check_output(args))
            self.assertEqual(out["nodes"][1]["available_pct_vs_peer"],50)
            for lang in ("ko","en"):
                html=subprocess.check_output(args+["--html","--lang",lang],text=True)
                self.assertIn("<meter",html)
                self.assertIn("default-src 'none'",html)
                for val in ("<script", "not_public", "private-node", "second", "http://", "https://"):
                    self.assertNotIn(val,html)
            self.assertEqual(list(Path(root).iterdir()),[p])
