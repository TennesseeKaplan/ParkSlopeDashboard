import unittest

from event_review import prepare, review_board

SOURCE = {"id": "official", "name": "Organizer", "format": "official"}


def event(title="Freewrite", **details):
    return {
        "id": title, "title": title, "venue": "MITU580", "date": "2027-01-07",
        "url": "https://example.org/" + title.replace(" ", "-"),
        "source": SOURCE["id"], "time": "7 PM", "categories": [],
        "description": "Join other writers for a focused writing session and conversation about your work.",
        **details,
    }


class DiscoveryRules(unittest.TestCase):
    def test_price_and_writing_classification(self):
        for details, expected in [
            (dict(price_terms="$12"), "paid"),
            (dict(price_terms="Free for members"), "conditional"),
            (dict(price_terms="Free with museum admission"), "conditional"),
            (dict(price_terms="Required donation of $10"), "conditional"),
            (dict(price_terms="Free with registration", rsvp=True), "free"),
            (dict(price_terms="Optional donation of $10"), "free"),
            (dict(), "unknown"),
        ]:
            with self.subTest(details=details):
                row = prepare(event(**details), SOURCE)
                self.assertEqual(row["price_state"], expected)
                self.assertEqual(row["free"], expected == "free")
                self.assertIn("Writers", row["categories"])
        reading = prepare(event("Poetry reading", description="The author reads selected poems and signs copies of his latest collection."), SOURCE)
        self.assertNotIn("Writers", reading["categories"])
        self.assertIn("Arts & culture", reading["categories"])
        self.assertIn("Writers", prepare(event("Writers' drinks"), SOURCE)["categories"])

    def test_eligibility_and_performance_location(self):
        for row in [
            event("Brooklyn Women’s Writing Group"),
            event("LGBTQ+ mixer", audience="An LGBTQ mixer"),
            event("Queer Writers of Queens"),
            event("Sunday Special", venue="Sugardaddy's Gentlemen's Club"),
            event("Online Freewrite", online=True),
        ]:
            self.assertEqual(prepare(row, SOURCE)["decision"], "ineligible")
        self.assertEqual(prepare(event(description=""), SOURCE)["decision"], "unknown")
        self.assertEqual(prepare(event(organizer="Theater Mitu", venue="59E59 Theaters"), SOURCE)["neighborhood"], "Midtown East")
        self.assertEqual(prepare(event(organizer="Touring company", venue="MITU580"), SOURCE)["neighborhood"], "Gowanus")

    def test_preferred_price_and_source_provenance(self):
        official = event(price_terms="$12")
        second = event(source="another", price_terms="")
        board, _ = review_board([official, second], [SOURCE, {**SOURCE, "id": "another"}])
        self.assertEqual(len(board), 1)
        self.assertEqual(board[0]["sourceIds"], ["official", "another"])
        self.assertEqual(board[0]["price_state"], "paid")


if __name__ == "__main__":
    unittest.main()
