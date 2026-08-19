"""dart._date_chunks 회귀 테스트.

DART 공시검색은 corp_code 없이 3개월을 넘기면 오류(100)를 내므로, 클라이언트가
기간을 90일 조각으로 나눈다. 조각이 겹치거나 하루라도 빠지면 집계가 조용히
틀어지므로 경계를 못박아 둔다.
"""

import unittest

from farosdata.dart import _date_chunks


class DateChunksTest(unittest.TestCase):
    def test_single_day(self):
        self.assertEqual(
            list(_date_chunks("20260819", "20260819", days=90)),
            [("20260819", "20260819")],
        )

    def test_within_one_chunk(self):
        self.assertEqual(
            list(_date_chunks("20260101", "20260331", days=90)),
            [("20260101", "20260331")],
        )

    def test_exact_chunk_boundary(self):
        # 90일 조각: 1/1 + 89일 = 3/31. 다음 조각은 4/1부터 — 겹침도 구멍도 없다.
        chunks = list(_date_chunks("20260101", "20260401", days=90))
        self.assertEqual(chunks, [("20260101", "20260331"), ("20260401", "20260401")])

    def test_six_months_covers_everything(self):
        chunks = list(_date_chunks("20260218", "20260819", days=90))
        # 시작·끝이 보존되고, 인접 조각은 정확히 하루 차이로 이어진다.
        self.assertEqual(chunks[0][0], "20260218")
        self.assertEqual(chunks[-1][1], "20260819")
        for (_, prev_end), (next_start, _) in zip(chunks, chunks[1:]):
            from datetime import date, timedelta

            prev = date(int(prev_end[:4]), int(prev_end[4:6]), int(prev_end[6:8]))
            nxt = date(int(next_start[:4]), int(next_start[4:6]), int(next_start[6:8]))
            self.assertEqual(nxt - prev, timedelta(days=1))


if __name__ == "__main__":
    unittest.main()
