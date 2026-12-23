import unittest
from unittest.mock import patch

from conversation_graph import extract_turns, merge_facts
from preprocessing.dictionary_summary.agent import select


def fact(subject, value, quote, relation="is"):
    return dict(subject=subject, relation=relation, object=value, quote=quote)


class ConversationGraphTests(unittest.TestCase):
    @patch("conversation_graph.structured")
    def test_turn_and_speaker_attribution(self, structured):
        turns = [
            dict(user="Venue is Beacon Hall.", assistant="Audience limit is 90."),
            dict(user="Audience limit is 90.", assistant="Venue is Beacon\nHall."),
        ]
        structured.return_value = [
            fact("Venue", "Beacon Hall", "Venue is Beacon Hall."),
            fact("Audience limit", "90", "Audience limit is 90."),
        ]
        result = extract_turns(turns, 15, {})
        self.assertEqual(result["skipped"], [])
        self.assertEqual([(f["turn"], f["speaker"]) for f in result["facts"]],
                         [(16, "assistant"), (16, "user")])
        self.assertEqual(result["facts"][0]["quote"], "Venue is Beacon\nHall.")
        structured.assert_called_once()

    @patch("conversation_graph.structured")
    def test_individual_skips(self, structured):
        structured.return_value = [
            None,
            fact("Venue", "Beacon Hall", "Beacon Hall", "is much too far away"),
            fact("Venue", "Beacon Hall", "Beacon Hall"),
            fact("Budget", "Hall", "Hall"),
            fact("Venue", "Beacon Hall", "Hall"),
            fact("Venue", "storm water caused major damage", "major damage", "because"),
        ]
        result = extract_turns([dict(user="The Venue is Beacon", assistant="Hall. Major damage means major damage.")], 1, {})
        self.assertEqual(result["facts"], [])
        self.assertEqual(result["skipped"], [
            dict(record=1, reason="missing fact field"),
            dict(record=2, reason="unsupported relation"),
            dict(record=3, reason="unsupported quote"),
            dict(record=4, reason="subject not in turns"),
            dict(record=5, reason="object not supported by quote"),
            dict(record=6, reason="object not supported by quote"),
        ])

    @patch("conversation_graph.structured")
    def test_korean_and_reason_paraphrase(self, structured):
        structured.return_value = [
            fact("공연 장소", "서울홀", "서울홀로 옮깁니다."),
            fact("공연 변경", "침수 피해 복구", "침수 피해가 발생했습니다.", "because"),
            fact("공연 인원", "120명", "120명까지 입장합니다."),
        ]
        result = extract_turns([
            dict(user="공연은 어디에서 하나요?", assistant="서울홀로 옮깁니다. 침수 피해가 발생했습니다. 120명까지 입장합니다.")
        ], 2, {})
        self.assertEqual(result["skipped"], [])
        self.assertEqual([f["object"] for f in result["facts"]], ["서울홀", "침수 피해 복구", "120명"])

    @patch("conversation_graph.structured")
    def test_limits_and_model_response_shape(self, structured):
        turns = [dict(user="x" * 11_999, assistant="한")]
        for bad_turns, first_turn, message in (
            ([dict(turns[0], assistant="한글")], 1, "12,000"),
            (turns, True, "first_turn"),
            ([dict(user="hello", assistant=None)], 1, "turns"),
            ([], 1, "turns"),
        ):
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                extract_turns(bad_turns, first_turn, {})
        structured.assert_not_called()
        structured.side_effect = [[], {}]
        self.assertEqual(extract_turns(turns, 1, {}), dict(facts=[], skipped=[]))
        with self.assertRaisesRegex(ValueError, "array"):
            extract_turns(turns, 1, {})

    def test_merge_corrections_and_stable_order(self):
        def at(turn, subject, value, relation="is", speaker="user"):
            return dict(fact(subject, value, value, relation), turn=turn, speaker=speaker)

        facts = [
            at(1, "Main Venue", "Pier Warehouse"),
            at(3, "main_venue", "Beacon Hall"),
            at(4, "Main Venue", "Beacon Hall"),
            at(4, "Main Venue", "Beacon Hall", speaker="assistant"),
            at(4, "Main Venue", "Beacon Annex"),
            at(4, "Main Venue", "flood repairs", "because"),
            at(4, "Pier Warehouse", "Beacon Hall", "replaced_by"),
            at(2, "Capacity", "90"),
            at(3, "Webinar", "Monday", "scheduled_for"),
            at(5, "Webinar", "Friday", "scheduled_for"),
            at(2, "Meetup", "Park", "located_at"),
            at(5, "Meetup", "Plaza", "located_at"),
        ]
        result = merge_facts(facts)
        self.assertEqual(result, merge_facts(facts[::-1]))
        self.assertEqual(result, merge_facts(result["facts"]))
        self.assertEqual(len(result["facts"]), 10)
        self.assertEqual({f["object"]: f["superseded_by"] for f in result["facts"] if "superseded_by" in f},
                         {"Pier Warehouse": 4, "Monday": 5, "Park": 5})
        self.assertEqual(result["text"].splitlines()[1:], [
            "Meetup: Plaza [t5] | earlier: Park [t2]",
            "Webinar: Friday [t5] | earlier: Monday [t3]",
            "Main Venue: flood repairs [t4] | Beacon Annex [t4] | earlier: Pier Warehouse [t1]",
            "Main Venue / Pier Warehouse: Beacon Hall [t4]",
            "Capacity: 90 [t2]",
        ])

    @patch("conversation_graph.structured")
    def test_free_form_relations(self, structured):
        item = fact("The Crossing", "14 minutes", "It runs for 14 minutes.", "HAS-duration")
        structured.return_value = [item, dict(item, relation="x" * 41)]
        result = extract_turns([dict(user="The Crossing", assistant=item["quote"])], 1, {})
        self.assertEqual(result["facts"][0]["relation"], "has_duration")
        self.assertEqual(result["skipped"], [dict(record=2, reason="unsupported relation")])
        first, = result["facts"]
        self.assertEqual(len(merge_facts([first, dict(first, relation="has duration")])["facts"]), 1)

    @patch("conversation_graph.structured")
    def test_explicit_fields_and_dictionary_results(self, structured):
        turns = [
            dict(user="Accessible entrance = East courtyard\nCapacity: 90", assistant="Venue: Hall"),
            dict(user="  Accessible entrance: North ramp  ", assistant="OK"),
        ]
        structured.side_effect = [[], [fact("Accessible entrance", "North ramp", "North ramp")],
                                  ValueError("truncated")]
        result = extract_turns(turns, 3, {})
        self.assertEqual([f["object"] for f in result["facts"]], ["East courtyard", "90", "North ramp"])
        self.assertEqual(extract_turns(turns, 3, {}), result)
        with self.assertRaisesRegex(ValueError, "truncated"):
            extract_turns(turns, 3, {})
        merged = merge_facts(result["facts"])
        self.assertIn("Accessible entrance: North ramp [t4] | earlier: Accessible entrance = East courtyard [t3]",
                      merged["text"])
        self.assertEqual([f["superseded_by"] for f in merged["facts"] if "superseded_by" in f], [4])
        self.assertEqual(select(turns, max_bytes=None),
                         ('{"capacity": "90", "accessible entrance": "North ramp"}', 2))
        self.assertEqual(select(turns, max_bytes=None, recent=1), ('{"capacity": "90"}', 1))

    def test_current_quote_takes_precedence_over_earlier_quote(self):
        old_quote = "Venue: Pier Warehouse, owned by the town."
        facts = [
            dict(fact("Venue", "Pier Warehouse", old_quote), turn=1, speaker="user"),
            dict(fact("Warehouse", "town", old_quote, "owned by"), turn=1, speaker="user"),
            dict(fact("Venue", "Beacon Hall", "Venue: Beacon Hall"), turn=2, speaker="user"),
        ]
        text = merge_facts(facts)["text"]
        self.assertEqual(text.splitlines()[1:], [
            "Venue: Beacon Hall [t2]",
            "Warehouse: Venue: Pier Warehouse, owned by the town. [t1]",
        ])

    def test_invalid_client_facts(self):
        valid = dict(fact("Venue", "Hall", "Hall"), turn=1, speaker="user")
        for data in ({}, [None], [dict(valid, turn=True)], [dict(valid, turn="1")],
                     [dict(valid, speaker="system")], [dict(valid, quote=" ")],
                     [dict(valid, relation=[])], [dict(valid, object=9)]):
            with self.subTest(data=data), self.assertRaises(ValueError):
                merge_facts(data)
