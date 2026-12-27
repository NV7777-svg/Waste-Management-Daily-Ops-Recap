import copy
from datetime import date
import json
from pathlib import Path
import sqlite3
import unittest
import recap_demo as r

HERE=Path(__file__).parent
def fixture():
    return r.load(HERE/"fixture.json")
def config():
    return r.load(HERE/"config.json")
NOW=r.stamp("2026-12-22T10:30:00+00:00")

class ModelTests(unittest.TestCase):
    def test_north_metrics_and_boundary(self):
        b=r.summarize(fixture(),config(),NOW)
        self.assertEqual((b["fullness"],b["age"],b["guest_uses"],b["active_cans"]),(2,1,140,2))
        self.assertEqual(b["prior_fullness"],1)
        self.assertEqual(b["fullness_change_pct"],100)
        self.assertEqual([w["order_id"] for w in b["open_work_orders"]],["WO-DEMO-1"])
        self.assertEqual(b["hourly"]["0"]["Fullness"],1)
        self.assertEqual(b["hourly"]["23"]["Age"],1)
    def test_moved_asset(self):
        cfg=config();cfg["site"]="South Campus"
        b=r.summarize(fixture(),cfg,NOW)
        self.assertEqual((b["fullness"],b["guest_uses"],b["active_cans"]),(1,62,1))
        self.assertEqual([w["order_id"] for w in b["open_work_orders"]],["WO-DEMO-2"])
        self.assertIsNone(b["fullness_change"])
    def test_stale_check_and_incomplete_day(self):
        for key,value in [("coverage_from","2026-12-20T06:00:00+00:00"),
                          ("coverage_through","2026-12-22T04:59:59+00:00")]:
            data=fixture();data[key]=value
            with self.subTest(key=key),self.assertRaises(ValueError):
                r.summarize(data,config(),NOW)
    def test_stale_check_separate_from_coverage(self):
        data=fixture();data["checked_at"]="2026-12-22T05:15:00+00:00"
        with self.assertRaisesRegex(ValueError,"stale"):
            r.summarize(data,config(),r.stamp("2026-12-22T12:30:00+00:00"))
    def test_fresh_zero_events(self):
        data=fixture();data["collections"]=[]
        b=r.summarize(data,config(),NOW)
        self.assertEqual(b["fullness"],0);self.assertEqual(b["active_cans"],2)
        self.assertIsNone(b["fullness_change_pct"])
    def test_dedup_and_conflict(self):
        data=fixture();data["collections"].append(copy.deepcopy(data["collections"][0]))
        self.assertEqual(r.summarize(data,config(),NOW)["prior_fullness"],1)
        data["collections"][-1]["guest_uses"]=9
        with self.assertRaisesRegex(ValueError,"Conflicting"):
            r.summarize(data,config(),NOW)
    def test_overlap_and_missing_assignment(self):
        data=fixture();data["assignments"][0]["ends"]=None
        with self.assertRaisesRegex(ValueError,"Overlapping"):
            r.summarize(data,config(),NOW)
        data=fixture();data["collections"][0]["serial"]="OTHER"
        with self.assertRaisesRegex(ValueError,"assignment"):
            r.summarize(data,config(),NOW)
    def test_daylight_saving(self):
        for d,h in [(date(2026,3,8),23),(date(2026,11,1),25)]:
            a,b=r.window(d,"America/New_York")
            self.assertEqual((b-a).total_seconds()/3600,h)
    def test_naive_timestamp_rejected(self):
        with self.assertRaises(ValueError):r.stamp("2026-12-21T01:00:00")

class DeliveryTests(unittest.TestCase):
    def setUp(self): self.db=sqlite3.connect(":memory:");self.calls=[]
    def tearDown(self):self.db.close()
    def provider(self,name,result):
        def run():self.calls.append(name);return result
        return run
    def test_success_and_duplicate(self):
        p=self.provider("primary","accepted");f=self.provider("fallback","accepted")
        self.assertEqual(r.simulate_delivery(self.db,"A",p,f),"primary_accepted")
        self.assertEqual(r.simulate_delivery(self.db,"A",p,f),"suppressed:primary_accepted")
        self.assertEqual(self.calls,["primary"])
    def test_confirmed_failure_fallback(self):
        self.assertEqual(r.simulate_delivery(self.db,"A",self.provider("p","rejected"),self.provider("f","accepted")),"fallback_accepted")
        self.assertEqual(self.calls,["p","f"])
    def test_ambiguous_delivery_blocks_retry(self):
        p=self.provider("p","unknown");f=self.provider("f","accepted")
        self.assertEqual(r.simulate_delivery(self.db,"A",p,f),"review_required")
        self.assertEqual(r.simulate_delivery(self.db,"A",p,f),"suppressed:review_required")
        self.assertEqual(self.calls,["p"])
    def test_fallback_failure(self):
        p=self.provider("p","rejected");f=self.provider("f","rejected")
        self.assertEqual(r.simulate_delivery(self.db,"A",p,f),"failed")
        self.assertEqual(r.simulate_delivery(self.db,"A",p,f),"suppressed:failed")
        self.assertEqual(self.calls,["p","f"])
    def test_exception_unknown_not_fallback(self):
        def crash():raise TimeoutError()
        self.assertEqual(r.simulate_delivery(self.db,"A",crash,self.provider("f","accepted")),"review_required")
        self.assertEqual(self.calls,[])
    def test_interrupted_claim_suppresses_retry(self):
        self.db.execute("CREATE TABLE delivery(report_key TEXT PRIMARY KEY,status TEXT NOT NULL)")
        self.db.execute("INSERT INTO delivery VALUES('A','claimed')");self.db.commit()
        self.assertEqual(r.simulate_delivery(self.db,"A",self.provider("p","accepted"),self.provider("f","accepted")),"suppressed:claimed")
        self.assertEqual(self.calls,[])

if __name__=="__main__":
    unittest.main()
