import unittest
from es_disk_offline import analyze


def report(ts=100, available=10, capacity=100):
    return {"cluster_name":"secret", "nodes":{"private-node":{
        "fs":{"timestamp":ts, "total":{"total_in_bytes":capacity,"available_in_bytes":available},
              "io_stats":{"devices":[{"device_name":"private","read_operations":5}]}},
        "indices":{"merges":{"current":2}}, "thread_pool":{"write":{"queue":3}}}}}


class Offline(unittest.TestCase):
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
