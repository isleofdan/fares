from datetime import date, timedelta
import unittest
from fares import trip_watch as watch

class Rejected(Exception):
    pass

class Tests(unittest.TestCase):
    def test_end_to_end_fake_provider(self):
        d,r = [(date.today()+timedelta(days=n)).isoformat() for n in (4,9)]
        job = {"id":"fare-watch-"+"a"*36,"version":1,"trip":{"origin":"HND","dest":"BCN","depart":d,"return":r,"cabin":"business"}}
        seen=[]
        def api(p,key,body=None):
            if p=="/due": return {"due":[job]}
            seen.append(body)
        def search(dest,cabin,depart,ret,*,origin):
            self.assertEqual((dest,cabin,depart,ret,origin),("BCN","business",d,r,"HND"))
            base=dict(outbound_date=d,origin_airport="HND",dest_airport="BCN",segment_cabins="business",flight_numbers="ZZ1",price=4300,stops=0)
            rows=[base,{**base,"price":3900,"stops":1,"flight_numbers":"YY1 YY2"},{**base,"price":1,"segment_cabins":"economy"},{**base,"price":2,"origin_airport":"NRT"},{**base,"price":3,"outbound_date":r}]
            return type("Answer",(),{"itineraries":rows})()
        self.assertEqual(watch.run("a"*64,api=api,search=search,blocked=Rejected),{"checked":1,"unavailable":0,"raced":0})
        self.assertEqual(seen[0]["result"]["nonstop"]["price"],4300)
        self.assertEqual(seen[0]["result"]["connection"]["price"],3900)

    def test_blocked_stops_and_is_not_zero(self):
        job={"id":"fare-watch-"+"a"*36,"version":1,"trip":{"origin":"TYO","dest":"BCN","depart":"2030-04-09","return":"2030-04-16","cabin":"first"}}
        saved=[]
        def api(p,key,body=None):
            if p=="/due": return {"due":[job,job]}
            saved.append(body["result"])
        def search(*args,**kwargs): raise Rejected()
        self.assertEqual(watch.run("a"*64,api=api,search=search,blocked=Rejected)["checked"],1)
        self.assertEqual(saved[0]["state"],"unavailable")
        trip=job["trip"]
        self.assertEqual(watch.clean_rows([],trip)["state"],"empty")
        self.assertEqual(watch.clean_rows([{}],trip)["state"],"no-match")

    def test_bad_key_and_job_never_contact_source(self):
        def nope(*a,**k): self.fail("Called unexpected route")
        with self.assertRaises(ValueError):
            watch.run("",api=nope,search=nope,blocked=Rejected)
        with self.assertRaises(ValueError):
            watch.run("a"*64,api=lambda *_: {"due":[{}]},search=nope,blocked=Rejected)

    def test_secure_key_file(self):
        import os
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from fares import config
        if os.name != "posix":
            return
        with tempfile.TemporaryDirectory() as directory, patch.object(config,"DATA_DIR",Path(directory)), patch.dict(os.environ,{},clear=True):
            p=Path(directory)/"trip-watch.key"
            p.write_text("a"*64+"\n")
            p.chmod(0o644)
            with self.assertRaises(ValueError):
                watch.load_key()
            p.chmod(0o600)
            self.assertEqual(watch.load_key(),"a"*64)
            p.rename(p.with_name("elsewhere"))
            p.symlink_to(p.with_name("elsewhere"))
            with self.assertRaises(OSError):
                watch.load_key()
