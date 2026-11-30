import importlib.util
import sys
import unittest
from types import ModuleType, SimpleNamespace
from unittest.mock import patch
from fares import trip_watch as w


def source_parser():
    # Isolate the actual result parser from HTTP and optional query dependencies.
    mods = {n:ModuleType(n) for n in ('fast_flights','primp','selectolax','selectolax.lexbor')}
    for n in ('FlightQuery','Passengers','create_query'):
        setattr(mods['fast_flights'],n,None)
    mods['primp'].Client=None
    mods['selectolax.lexbor'].LexborHTMLParser=None
    spec=importlib.util.spec_from_file_location('window_source_parser',w.__file__.replace('trip_watch.py','gflights.py'))
    mod=importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules,{**mods,'window_source_parser':mod}):
        spec.loader.exec_module(mod)
    return mod


KEY='a'*64
JOB={
    'id':'fare-watch-'+'a'*36,'version':1,'total':18,
    'trip':{'origin':'HND','dest':'BCN','cabin':'business','mode':'window','depart':'2027-10-01','latestDepart':'2027-10-03','minNights':7,'maxNights':7},
    'pairs':[{'depart':f'2027-10-0{i}','return':f'2027-10-{i+7:02}'} for i in (1,2,3)],
}


class Windows(unittest.TestCase):
    def test_arrival_from_final_leg_and_missing_does_not_remove_legacy_offer(self):
        m=source_parser()
        a=[None]*23
        for i,item in {3:'HND',6:'CDG',16:3,20:[2027,10,1],21:[2027,10,1],22:['ZZ',1]}.items():
            a[i]=item
        b=[None]*23
        for i,item in {3:'CDG',6:'BCN',16:3,20:[2027,10,2],21:[2027,10,2],22:['ZZ',2]}.items():
            b[i]=item
        flight=[None,['ZZ'],[a,b],None,None,None,None,None,None,888]
        item=[flight,[[None,3600]]]
        payload=[None,None,[[item]],None]
        rows=m.parse_payload(payload)
        self.assertEqual(rows[0]['arrival_date'],'2027-10-02')
        trip={k:JOB['trip'][k] for k in ('origin','dest','cabin')}|JOB['pairs'][0]
        self.assertEqual(w.clean_rows(rows,trip,(7,7))['state'],'no-match')
        self.assertEqual(w.clean_rows(rows,trip,(6,6))['connection']['arrival'],'2027-10-02')
        b[21]=[2027,2,31]
        rows=m.parse_payload(payload)
        self.assertEqual(w.clean_rows(rows,trip,(7,7))['state'],'unverified')
        self.assertEqual(w.clean_rows(rows,trip)['connection']['price'],3600)

    def test_mixed_attempts_fail_closed_and_preserve_first_result(self):
        writes=[];calls=[]
        def api(url,token,data=None):
            if url=='/due?flex=1':return {'flex':1,'due':[JOB]}
            writes.append(data)
        def src(dest,cabin,dep,ret,*,origin):
            calls.append(dep)
            if len(calls)>1:raise RuntimeError()
            return SimpleNamespace(itineraries=[{'outbound_date':dep,'arrival_date':dep,'origin_airport':origin,'dest_airport':dest,
                                                 'segment_cabins':cabin,'stops':0,'price':4210,'flight_numbers':'ZZ5'}])
        self.assertEqual(w.run_windows(KEY,api=api,search=src,sleep=lambda _:None),
                         {'checked':1,'unavailable':1,'raced':0,'pairs':2})
        self.assertEqual([p['state'] for p in writes[0]['result']['pairs']],['observed','unavailable'])
        self.assertEqual(len(calls),2)

    def test_legacy_server_response_skipped(self):
        self.assertIsNone(w.run_windows(KEY,api=lambda *a:{'due':[JOB]},search=lambda *a:self.fail('legacy job searched')))

    def test_bad_sampling_job_rejected_before_any_request(self):
        with self.assertRaises(ValueError):
            w.run_windows(KEY,api=lambda *a:{'flex':1,'due':[JOB|{'pairs':JOB['pairs']*2}]},search=lambda *a:self.fail('invalid job searched'))
