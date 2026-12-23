import unittest

from carts.audit import check

HEADER = "Cart,SKU,Pick,Bag1,Qty1,Bag2,Qty2,Bag3,Qty3,Bag4,Qty4\n"
ORDERS = {"B01": {"A": 2, "B": 1}, "B02": {"A": 1}}
GOOD = HEADER + "1,A,3,B01,2,B02,1,,0,,0\n1,B,1,B01,1,B02,0,,0,,0\n"


class AuditTests(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(check(ORDERS, GOOD), {"rows": 2, "units": 4, "orders": 2})

    def test_corrupt_records(self):
        cases = [
            GOOD.replace("B01,2,B02,1", "B01,1,B02,2"),
            GOOD.replace("1,B,1,B01,1,B02,0,,0,,0\n", ""),
            GOOD + "1,A,3,B01,2,B02,1,,0,,0\n",
            GOOD.replace("B01,2,B02,1", "B02,1,B01,2"),
            GOOD.replace("B02,0", "B02,1"),
            GOOD.replace("B01,2", "B01,02"),
            GOOD.replace(",,0,,0", ",,1,,0"),
            GOOD.replace("Cart,SKU", "cart,SKU"),
            GOOD.replace("1,A,3", "1,A,4"),
            GOOD.replace("1,B,1", "2,B,1"),
            GOOD.replace("B02,0", "B03,0"),
            GOOD.replace("1,A,3", '1,"A,3'),
            GOOD.replace("1,A,3", "1,A,3,extra"),
        ]
        for text in cases:
            with self.subTest(text=text), self.assertRaises(ValueError):
                check(ORDERS, text)

    def test_invalid_orders(self):
        for orders in ({}, {"B1": {"A": 1}}, {"B01": {"a": 1}},
                       {"B01": {"A": True}}, {"B01": {"A": 0}},
                       {"B01": {"A": 1000001}}, {"B01": []}):
            with self.subTest(orders=orders), self.assertRaises(ValueError):
                check(orders, GOOD)

    def test_full_wave_may_reorder(self):
        orders = {f"B{i:02}": {"A": 1} for i in range(1, 13)}
        lines = []
        bags = list(reversed(list(orders)))
        for cart in range(3):
            seats = ",".join(f"{b},1" for b in bags[cart * 4:cart * 4 + 4])
            lines.append(f"{cart + 1},A,4,{seats}\n")
        self.assertEqual(check(orders, HEADER + "".join(lines))["units"], 12)

    def test_short_last_cart(self):
        orders = {f"B{i:02}": {"A": 1} for i in range(1, 6)}
        text = HEADER + "1,A,4,B01,1,B02,1,B03,1,B04,1\n2,A,1,B05,1,,0,,0,,0\n"
        self.assertEqual(check(orders, text)["orders"], 5)


if __name__ == "__main__":
    unittest.main()
