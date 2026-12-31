import unittest,tempfile
from pathlib import Path
from vedzora_studio.providers import ModelFile, ImageAdapter, KokoroAdapter, StudioError
from vedzora_studio.core import sha
class ProviderTests(unittest.TestCase):
 def test_pin_and_no_download(self):
  with tempfile.TemporaryDirectory() as td:
   p=Path(td)/'model.gguf';p.write_bytes(b'fixture')
   self.assertEqual(ModelFile(p,sha(p)).check(),p.resolve())
   with self.assertRaises(StudioError):ModelFile(p,'0'*64).check()
   with self.assertRaises(StudioError):ModelFile(Path(td)/'missing.gguf','0'*64).check()
 def test_local_image_adapter_refuses_remote_or_bad_seed(self):
  with tempfile.TemporaryDirectory() as td:
   p=Path(td)/'model.gguf';p.write_bytes(b'fixture');a=ImageAdapter(Path(td)/'missing',ModelFile(p,sha(p)))
   with self.assertRaises(StudioError):a.generate('boy',Path(td)/'a.png',-1)
 def test_tts_preserves_venv_symlink(self):
  import os,sys
  with tempfile.TemporaryDirectory() as td:
   v=Path(td)/".venv"/"bin";v.mkdir(parents=True)
   exe=v/"python"
   try:exe.symlink_to(sys.executable)
   except OSError:self.skipTest("symlinks unavailable")
   a=KokoroAdapter(exe,Path(td),{})
   self.assertEqual(a.python,exe.absolute())
   self.assertNotEqual(a.python,exe.resolve())
if __name__=='__main__':unittest.main()
