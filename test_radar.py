import datetime
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock
import radar

CONFIG = json.loads(radar.DEFAULT_CONFIG.read_text())
PAPER = {"pmid":"1234", "id":"1234", "source":"MED", "doi":"10.1000/Example",
         "title":"Single-cell asthma and senescence", "firstPublicationDate":"2026-12-16",
         "authorList":{"author":[{"fullName":"Nawijn MC","authorId":{
             "type":"ORCID","value":"0000-0003-3372-6521"}}]}}

class RadarTests(unittest.TestCase):
    def test_author_and_index_query(self):
        q=list(radar.make_queries(CONFIG,"2026-12-04","2026-12-17","2026-11-27"))
        self.assertEqual(len(q),6)
        self.assertIn("AUTHORID:",q[0][1])
        self.assertIn("FIRST_IDATE:[2026-11-27 TO 2026-12-17]",q[0][1])
    def test_identity(self):
        self.assertEqual(radar.identity(PAPER,CONFIG["experts"][0]),"ORCID")
        self.assertIsNone(radar.identity(PAPER,CONFIG["experts"][1]))
    def test_rank_dedup_and_outputs(self):
        with mock.patch.object(radar,"search",return_value=[PAPER,PAPER]):
            e=radar.shortlist(CONFIG,14,datetime.date(2026,12,17))
        self.assertEqual(len(e),1)
        self.assertIn("doi:10.1000/example",e[0]["keys"])
        self.assertIn("精读问题",radar.render(e))
        self.assertIn("UR  - https://pubmed.ncbi.nlm.nih.gov/1234/",radar.render_ris(e))
    def test_pagination_failure_is_not_an_empty_digest(self):
        with mock.patch.object(radar,"get_json",return_value={
                "hitCount":2,"resultList":{"result":[PAPER]}, "nextCursorMark":"*"}):
            with self.assertRaises(ValueError):
                list(radar.search("asthma"))
    def test_source_fallback(self):
        with mock.patch.object(radar,"search",side_effect=OSError("offline")), \
             mock.patch.object(radar,"pubmed_search",return_value=[PAPER]) as fallback:
            entries=radar.shortlist(CONFIG,14,datetime.date(2026,12,17))
        self.assertEqual(len(entries),1)
        self.assertEqual(fallback.call_count,6)
    def test_atomic_state(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"nested"/"state.json"
            radar.atomic_write(p,'["pmid:1234"]')
            self.assertEqual(json.loads(p.read_text()),["pmid:1234"])
    def test_zotero_is_read_only_and_redacted(self):
        with mock.patch.object(radar,"get_json",return_value=[{"title":"private"}]) as spy:
            self.assertNotIn("private",json.dumps(radar.probe_zotero()))
        self.assertTrue(spy.call_args.kwargs["local"])
