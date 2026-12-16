"""FR-05, 07, 08 and 12. Layout reuse and sample-scoped evidence."""
import tempfile
import unittest

import app.config as config
from app.db import db_session
from app.errors import ConflictError
from app.features import chips, mes, samples, spatial, test_data
from app.migrations import init_db, run_migrations


class LayoutLinksTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.addCleanup(config.configure_paths, config.DATA_DIR)
        config.configure_paths(root.name)
        init_db()
        run_migrations()
        self.site = dict(layer="L", name="P", cell="WAT", x=0, y=0)
        self.layout = dict(operator="tech", version="demo", origin="0", unit="um", orientation="XY",
                           sites=[dict(self.site, instance="a"), dict(self.site, instance="b", x=1)])
        self.q = {"sample_id": ["1"]}

    def sample(self, batch="01"):
        return samples.create_sample(dict(sample_code="JJtest", name="demo", category="CD", batch=batch))["id"]

    def test_independent_library_reuse_and_reconfigure(self):
        lib = spatial.create_layout(self.layout)
        self.assertEqual(spatial.list_layouts(), [lib])
        with self.assertRaises(ConflictError):
            spatial.create_layout(self.layout)
        apply = dict(action="map", library_id=lib["id"], operator="tech")
        a, b = self.sample(), self.sample("02")
        first = spatial.add_spatial(dict(apply, sample_id=a))
        spatial.add_spatial(dict(apply, sample_id=b))
        sites = spatial.get_spatial(self.q)["sites"]
        other = spatial.get_spatial({"sample_id": [str(b)]})["sites"]
        self.assertNotEqual(sites[0]["id"], other[0]["id"])
        opts = dict(self.layout, action="map", template_id=first["id"], sample_id=a, version="new")
        with self.assertRaises(LookupError):
            spatial.add_spatial(dict(opts, correction=dict(site_ids=[sites[0]["id"], other[1]["id"]],
                                                           reason="wrong", purpose="WAT")))
        spatial.add_spatial(dict(opts, correction=dict(site_ids=[s["id"] for s in sites], purpose="WAT",
                                                       reason="rev", metric="R")))
        rows = spatial.get_spatial(self.q)["sites"]
        self.assertEqual([s["purpose"] for s in rows], ["", "", "WAT", "WAT"])
        self.assertEqual([s["instance"] for s in rows], ["a", "b", "a", "b"])
        self.assertEqual(spatial.list_layouts(), [lib])

    def test_bad_layout(self):
        for bad in ([dict(self.site, x="NaN")], [dict(self.site, layer="")], [None]):
            with self.assertRaises(ValueError):
                spatial.create_layout(dict(self.layout, sites=bad))
        self.assertEqual(spatial.list_layouts(), [])

    def test_direct_site_and_filter(self):
        actor = dict(sample_id=self.sample(), operator="tech")
        lib = spatial.create_layout(self.layout)
        spatial.add_spatial(dict(actor, action="map", library_id=lib["id"]))
        sites = spatial.get_spatial(self.q)["sites"]
        source = test_data.create_test_data(dict(actor, metric_name="R", numeric_value=0, unit="ohm", test_name="WAT"))
        obs = dict(actor, action="observation", scope="site", state="confirmed", mapping_ref="demo",
                   observed_at="2026-04-01T04:00:00Z", test_data_id=source["id"])
        with self.assertRaises(ValueError):
            spatial.add_spatial(obs)
        spatial.add_spatial(dict(obs, site_id=sites[1]["id"]))
        def count(**filters):
            return spatial.get_spatial(dict(self.q, **{k: [str(v)] for k,v in filters.items()}))["independent_count"]
        self.assertEqual(count(metric="R", site_id=sites[1]["id"], since="2026-04-01T12:00:00+08:00"), 1)
        self.assertEqual(count(metric="R", site_id=sites[0]["id"]), 0)
        self.assertEqual(count(until="2026-04-01T04:00:00Z"), 0)
        self.assertEqual(count(metric="Q"), 0)

    def test_chip_scope_not_inherited(self):
        actor = dict(sample_id=self.sample(), operator="tech")
        route = mes.create_mes_sample_route(actor)
        ids = [chips.create_chip(dict(actor, chip_uid=f"C{i}", design="demo"))["id"] for i in range(3)]
        step = route["steps"][0]["id"]
        with db_session() as conn:
            conn.execute("UPDATE mes_sample_steps SET status='completed',chip_ids_json=? WHERE id=?", (str(ids[:2]),step))
        source = test_data.create_test_data(dict(actor, metric_name="R", numeric_value=0, unit="ohm", test_name="WAT"))
        obs = dict(actor, action="observation", sample_step_id=step, scope="region", state="confirmed",
                   mapping_ref="demo", test_data_id=source["id"])
        for target in (None, ids[2]):
            with self.assertRaises(ValueError):
                spatial.add_spatial(dict(obs, chip_id=target))
        for target in ids[:2]:
            spatial.add_spatial(dict(obs, chip_id=target))
        result = spatial.get_spatial(dict(self.q, step=[f"M{step}"]))
        self.assertEqual((len(result["observations"]),result["independent_count"]), (2,1))
        self.assertEqual(spatial.get_spatial(dict(self.q,step=["R1"]))["observations"], [])
