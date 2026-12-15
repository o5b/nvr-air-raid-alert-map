import unittest

from scripts.build_raion_data import community_codes


class CommunityCodeTests(unittest.TestCase):
    def test_mixed_namespaces_and_legacy_cache(self):
        districts = {'UA0102': ('UA01', {})}
        legacy = {'adm1_pcode': 'UA01', 'adm2_pcode': 'UA0102', 'adm3_pcode': 'UA0102003'}
        current = {
            'adm1_pcode': 'UKR.001',
            'adm2_pcode': 'UKR.001.001',
            'adm3_pcode': 'UKR.001.001.001',
            'adm1_srcid': 'UA01',
            'adm2_srcid': 'UA0102',
            'adm3_srcid': 'UA0102003',
        }
        for attrs in (current, legacy):
            self.assertEqual(community_codes(attrs, districts), legacy)

    def test_reject_mismatched_oblast(self):
        attrs = {'adm1_srcid': 'UA02', 'adm2_srcid': 'UA0102', 'adm3_srcid': 'UA0102003'}
        with self.assertRaises(ValueError):
            community_codes(attrs, {'UA0102': ('UA01', {})})
