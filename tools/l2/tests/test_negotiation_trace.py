import unittest

from negotiation_trace import rounds


class NegotiationTraceTests(unittest.TestCase):
    def test_ack_matches_participant_and_version(self):
        events = [
            {'type': 'NegotiationAck', 'conflict_version': 3, 'acknowledgments': [
                {'participant': 1, 'updating': True, 'itinerary_version': 2},
                {'participant': 0, 'updating': False, 'itinerary_version': 2},
            ]},
            {'type': 'NegotiationNotice', 'conflict_version': 3, 'participants': [0, 1]},
            {'type': 'NegotiationConclusion', 'conflict_version': 3, 'resolved': True,
             'table': [{'participant': 1, 'version': 12}]},
        ]
        updates = [{'type': 'ItinerarySet', 'data': {'participant': participant,
                                                     'itinerary_version': 2, 'plan': plan}}
                   for participant, plan in [(0, 4), (1, 1004)]]
        result, = rounds(events, updates)
        self.assertEqual(result['conflict_version'], 3)
        self.assertEqual(result['acks'][0]['matched_plan_id'], 1004)
        self.assertIsNone(result['acks'][1]['matched_plan_id'])
        self.assertEqual(result['selected_table'][0]['version'], 12)
