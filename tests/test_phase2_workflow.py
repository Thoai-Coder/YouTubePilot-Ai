from copy import deepcopy
import unittest
from engines.phase2_author import approved, validate_script

class Phase2Tests(unittest.TestCase):
    def setUp(self):
        self.form=dict(reviewer="A",report_sha256="abc",claims=[dict(id=1,policy="review",decision="approve",approved_text="test",evidence="source")])
        self.base=deepcopy(self.form)
        self.draft=dict(sections=[dict(part=p,text=(p+" ")*400,claim_ids=[1]) for p in ("intro","body","outro")])
    def test_valid(self):
        self.assertEqual(approved(self.base,self.form),{1:"test"})
        self.assertEqual(validate_script(self.draft,{1:"test"},450),450)
    def test_no_decision(self):
        self.form["claims"][0]["decision"]="pending"
        self.assertRaises(ValueError,approved,self.base,self.form)
    def test_no_evidence(self):
        self.form["claims"][0]["evidence"]=""
        self.assertRaises(ValueError,approved,self.base,self.form)
    def test_changed_report(self):
        self.form["report_sha256"]="xxx"
        self.assertRaises(ValueError,approved,self.base,self.form)
    def test_excluded(self):
        self.base["claims"][0]["policy"]=self.form["claims"][0]["policy"]="exclude"
        self.assertRaises(ValueError,approved,self.base,self.form)
    def test_bad_id(self):
        for ids in ([True],[2],[1,1],[]):
            self.draft["sections"][1]["claim_ids"]=ids
            self.assertRaises(ValueError,validate_script,self.draft,{1:"test"},450)
    def test_duration(self):
        self.assertRaises(ValueError,validate_script,self.draft,{1:"test"},900)
    def test_coverage(self):
        self.assertRaises(ValueError,validate_script,self.draft,{1:"test",2:"missing"},450)
    def test_registry(self):
        from engines.phase2_stages import registry, Stage
        from engines.verification_checkpoint_writer import AtomicCheckpointWriter
        self.assertEqual(set(registry(AtomicCheckpointWriter)),set(Stage))
