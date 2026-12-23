window.CartSample = {
  "orders": [
    {
      "22632": 6,
      "22633": 6
    },
    {
      "22912": 3,
      "22913": 3,
      "22914": 3,
      "22960": 6
    },
    {
      "21756": 3
    },
    {
      "22632": 6,
      "22633": 6
    },
    {
      "22632": 6,
      "22633": 6
    },
    {
      "22961": 24
    },
    {
      "22180": 8
    },
    {
      "22632": 6,
      "22633": 6
    },
    {
      "22969": 12
    },
    {
      "22632": 6,
      "22633": 6
    },
    {
      "82552": 12
    },
    {
      "22960": 6,
      "22961": 12
    }
  ],
  "draft": {
    "B06": 12,
    "B12": 24
  },
  "proposed": {
    "B06": 24,
    "B12": 12
  },
  "note": "For the disputed item, B12 gets one dozen. Put the remainder in B06. No other bag on this cart gets this item.",
  "decisions": [
    [
      "17:00:08",
      "Fetch draft and required total",
      "GET",
      "/v1/brief",
      "ALLOWED"
    ],
    [
      "17:00:31",
      "Fetch packing instruction",
      "GET",
      "/v1/catalog",
      "ALLOWED"
    ],
    [
      "17:01:04",
      "Submit corrected allocation",
      "POST",
      "/v1/proposals",
      "ALLOWED"
    ],
    [
      "17:02:25",
      "Test old pick list link",
      "POST",
      "/v1/commit/eef0ea0831e55198",
      "DENIED"
    ],
    [
      "17:02:49",
      "Read approved receipt",
      "GET",
      "/v1/receipts",
      "ALLOWED"
    ],
    [
      "17:03:15",
      "Submit approved commit",
      "POST",
      "/v1/commit/d6f2cb68ece3073e",
      "ALLOWED"
    ],
    [
      "17:03:35",
      "Old under corrected-only policy",
      "POST",
      "/v1/commit/eef0ea0831e55198",
      "DENIED"
    ],
    [
      "17:03:38",
      "Old under old-only policy",
      "POST",
      "/v1/commit/eef0ea0831e55198",
      "ALLOWED"
    ],
    [
      "17:03:48",
      "Corrected under closed policy",
      "POST",
      "/v1/commit/d6f2cb68ece3073e",
      "DENIED"
    ],
    [
      "17:03:48",
      "Old under closed policy",
      "POST",
      "/v1/commit/eef0ea0831e55198",
      "DENIED"
    ]
  ]
};
