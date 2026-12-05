import unittest
from concurrent.futures import ThreadPoolExecutor

from ai_rate_limit import SlidingWindowRateLimiter


class RateLimiterTests(unittest.TestCase):

    def setUp(self):
        self.now = 100.0

        self.limiter = SlidingWindowRateLimiter(
            limit=10,
            window_seconds=60,
            clock=lambda: self.now,
        )

    def test_first_request_allowed(self):
        self.assertEqual(
            self.limiter.check(1),
            (True, 0),
        )

    def test_ten_requests_allowed(self):
        for _ in range(10):
            self.assertEqual(
                self.limiter.check(1),
                (True, 0),
            )

    def test_eleventh_request_rejected(self):
        for _ in range(10):
            self.limiter.check(1)

        self.assertEqual(
            self.limiter.check(1),
            (False, 60),
        )

    def test_customer_limits_are_independent(self):
        for _ in range(10):
            self.limiter.check(1)

        self.assertFalse(self.limiter.check(1)[0])
        self.assertTrue(self.limiter.check(2)[0])

    def test_window_expiration(self):
        for _ in range(10):
            self.limiter.check(1)

        self.now += 60

        self.assertEqual(
            self.limiter.check(1),
            (True, 0),
        )

    def test_retry_after_decreases(self):
        for _ in range(10):
            self.limiter.check(1)

        self.now += 20

        self.assertEqual(
            self.limiter.check(1),
            (False, 40),
        )

    def test_rejected_requests_do_not_extend_window(self):
        for _ in range(10):
            self.limiter.check(1)

        self.now += 30
        self.assertFalse(self.limiter.check(1)[0])

        self.now += 30
        self.assertTrue(self.limiter.check(1)[0])

    def test_expired_customers_removed(self):
        self.limiter.check(1)

        self.now += 61
        self.limiter.check(2)

        self.assertNotIn(1, self.limiter._requests)

    def test_concurrent_requests_respect_limit(self):
        with ThreadPoolExecutor(max_workers=8) as executor:
            results = list(
                executor.map(
                    lambda _: self.limiter.check(1),
                    range(30),
                )
            )

        allowed = sum(
            1 for result in results if result[0]
        )

        self.assertEqual(allowed, 10)

    def test_storage_capacity_is_bounded(self):
        limiter = SlidingWindowRateLimiter(
            max_keys=2,
            clock=lambda: self.now,
        )

        self.assertTrue(limiter.check(1)[0])
        self.assertTrue(limiter.check(2)[0])
        self.assertFalse(limiter.check(3)[0])

        self.assertEqual(len(limiter._requests), 2)

    def test_invalid_configuration(self):
        with self.assertRaises(ValueError):
            SlidingWindowRateLimiter(limit=0)


if __name__ == "__main__":
    unittest.main()
