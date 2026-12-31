import json,tempfile,unittest
from pathlib import Path
from vedzora_studio.core import validate_plan, load_receipt, write_receipt, estimate_capacity, resolve_asset, StudioError

class StudioTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        (self.root/'frame.png').write_bytes(b'fixture')
        (self.root/'frame2.png').write_bytes(b'another pose')
        self.plan={"id":"demo","title":"Garden","style":"cartoon","preview":True,"scenes":[{"id":"first","duration":5,"poses":["frame.png","frame2.png"],"rights":"owned-original"}]}
    def tearDown(self):self.tmp.cleanup()
    def test_budget(self):
        self.assertEqual(estimate_capacity(8*3600,20*60),24)
        self.assertEqual(estimate_capacity(10*3600,20*60),30)
        self.assertEqual(estimate_capacity(8*3600,20*60,.15),20)
    def test_preview_and_no_unauthorized_media(self):
        self.assertEqual(validate_plan(self.plan,self.root)["fps"],24)
        self.plan["scenes"][0]["rights"]="unknown"
        with self.assertRaises(StudioError):validate_plan(self.plan,self.root)
    def test_no_network_or_outside_file(self):
        for path in ("https://example.com/a.png","../frame.png","/etc/passwd"):
            with self.subTest(path=path):
                with self.assertRaises(StudioError):resolve_asset(self.root,path)
    def test_real_final_requires_narration(self):
        self.plan["preview"]=False
        with self.assertRaises(StudioError):validate_plan(self.plan,self.root)
    def test_receipt_rejects_tampered_output(self):
        out=self.root/"video.mp4";out.write_bytes(b"abc")
        rec=self.root/"receipt.json";write_receipt(rec,out,"input1",{"kind":"test"})
        self.assertIsNotNone(load_receipt(rec,out,"input1"))
        self.assertIsNone(load_receipt(rec,out,"input2"))
        out.write_bytes(b"xyz");self.assertIsNone(load_receipt(rec,out,"input1"))
    def test_duplicate_scene_ids_fail(self):
        self.plan['scenes'].append(dict(self.plan['scenes'][0]))
        with self.assertRaises(StudioError):validate_plan(self.plan,self.root)
    def test_no_fake_static_animation(self):
        self.plan["scenes"][0]["poses"]=["frame.png"]
        with self.assertRaises(StudioError):validate_plan(self.plan,self.root)
        self.plan['scenes'][0]['poses']=['frame.png','frame.png']
        with self.assertRaises(StudioError):validate_plan(self.plan,self.root)
if __name__=="__main__": unittest.main()
