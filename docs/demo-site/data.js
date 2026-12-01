window.DEMO_DATA = {
  "commit": "517d705979bdf620c3b52ce6fabc18a6ae936211",
  "policy": {
    "auto": 80,
    "review": 65,
    "margin": 3,
    "min_name": 85
  },
  "companies": [
    {
      "id": "D01",
      "name": "Example Orchard Foods Limited",
      "address": "25 High Street",
      "postcode": "ZZ1 1AA"
    },
    {
      "id": "D02",
      "name": "Example Orchard Foods LLP",
      "address": "28 High Street",
      "postcode": "ZZ1 1AB"
    },
    {
      "id": "D03",
      "name": "Example Harbour Cafe Ltd",
      "address": "8 Market Road",
      "postcode": "ZZ2 2BB"
    },
    {
      "id": "D04",
      "name": "Example Pine Workshop",
      "address": "1 Main Road",
      "postcode": "ZZ3 3CC"
    }
  ],
  "cases": [
    {
      "label": "Clear match",
      "query": {
        "id": "Q1",
        "name": "Example Harbour Cafe",
        "address": "8 Market Rd",
        "postcode": "ZZ2 2BB"
      },
      "candidate_count": 4,
      "results": [
        {
          "record": {
            "id": "D03",
            "name": "Example Harbour Cafe Ltd",
            "address": "8 Market Road",
            "postcode": "ZZ2 2BB"
          },
          "score": 100.0,
          "status": "auto_match",
          "name_score": 100.0,
          "corroborated": true
        }
      ]
    },
    {
      "label": "Competing candidates",
      "query": {
        "id": "Q2",
        "name": "Example Orchard Foods",
        "address": "26 High Street",
        "postcode": "ZZ1 1AC"
      },
      "candidate_count": 4,
      "results": [
        {
          "record": {
            "id": "D01",
            "name": "Example Orchard Foods Limited",
            "address": "25 High Street",
            "postcode": "ZZ1 1AA"
          },
          "score": 82.86,
          "status": "review",
          "name_score": 100.0,
          "corroborated": true
        },
        {
          "record": {
            "id": "D02",
            "name": "Example Orchard Foods LLP",
            "address": "28 High Street",
            "postcode": "ZZ1 1AB"
          },
          "score": 82.86,
          "status": "review",
          "name_score": 100.0,
          "corroborated": true
        }
      ]
    },
    {
      "label": "Missing corroboration",
      "query": {
        "id": "Q3",
        "name": "Example Pine Workshop",
        "address": "",
        "postcode": ""
      },
      "candidate_count": 4,
      "results": [
        {
          "record": {
            "id": "D04",
            "name": "Example Pine Workshop",
            "address": "1 Main Road",
            "postcode": "ZZ3 3CC"
          },
          "score": 100.0,
          "status": "review",
          "name_score": 100.0,
          "corroborated": false
        }
      ]
    },
    {
      "label": "Unrelated record",
      "query": {
        "id": "Q4",
        "name": "Unrelated sample",
        "address": "99 River Lane",
        "postcode": "ZZ9 9ZZ"
      },
      "candidate_count": 0,
      "results": []
    }
  ]
};
