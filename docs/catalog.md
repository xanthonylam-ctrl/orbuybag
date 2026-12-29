# Create a local case library

[English](../README.md) · [中文](../README.zh-CN.md)

Write a UTF-8 JSON array. Give every case a stable, unique lowercase ID. Start from [the eight fictional entries](../orbuybag/demo.json) for complete bilingual examples. Use fictional records to test the structure before adding any real information.

```json
[
  {
    "id": "demo-paper",
    "category": "bag",
    "topic": "sizing",
    "entity": "纸样提包",
    "aliases": ["提包纸样", "Paper bag mock-up"],
    "title": "两款纸样的宽度",
    "queries": ["两款纸样的宽度差多少？", "Which paper pattern is wider?"],
    "facts": ["PX-30001 纸样宽 25 厘米。", "PX-30002 纸样宽 280 毫米。"],
    "advice": "请在同一平面摊开纸样。",
    "limit": "展开宽度无法说明成品容量。",
    "en": {
      "title": "Paper pattern width",
      "facts": ["PX-30001 is 25 cm wide.", "PX-30002 is 280 mm wide."],
      "advice": "Lay both patterns flat.",
      "limit": "Flat width cannot establish the finished capacity."
    },
    "sources": [],
    "locators": {
      "codes": ["PX-30001", "PX-30002"],
      "names": ["纸样提包", "Paper patterns"],
      "facts": [["宽度", "width"], ["宽度", "width"]]
    },
    "measures": {
      "scope": [["PX-30001"], ["PX-30002"]],
      "values": [
        ["width", "25", "cm", 1, "PX-30001"],
        ["width", "280", "mm", 2, "PX-30002"]
      ]
    }
  }
]
```

Save the example as `paper.json` outside the source tree. Use its actual path in place of `../paper.json`.

```sh
python -m orbuybag --catalog ../paper.json --ask "PX-30002 与 PX-30001 宽度差多少？"
```

The two widths differ by 30 mm. One entry is enough for a lookup. To train, supply at least two entries with distinct IDs.

## Required fields

| Field | Meaning |
| --- | --- |
| `id` | A stable identifier, 1–96 characters. Use lowercase ASCII letters, digits, underscore or hyphen. Start with a letter or digit. |
| `category` | `bag`, `wallet`, `watch`, `jewelry`, `shoe`, `apparel`, `glasses`, `luggage`, `accessory` or `general`. |
| `topic` | `design`, `history`, `care`, `materials`, `craft`, `evidence`, `sizing` or `service`. |
| `entity`, `aliases` | A clear name and 1–40 nonempty alternate names. Avoid brand-only aliases that match many items. |
| `queries` | 1–40 natural examples. Keep evaluation questions separate. |
| `title`, `facts`, `advice`, `limit` | A heading, 1–8 sourced statements, a concrete step and a scope limitation. Keep each fact understandable on its own. |
| `sources` | 1–12 objects with `title` and an HTTPS `url` for a reference entry. Fictional `demo-` IDs may have an empty list. |

Choose one type of library. Do not mix fictional and reference entries. The runtime checks the structure and link format. It cannot verify whether a linked page is current or supports a claim. Maintain rights and attribution records separately.

## Optional fields

- `en` supplies `title`, `facts`, `advice` and `limit` in English. Match the fact count and order exactly.
- `guide` supplies `keys`, `zh`, `en`, `point` and `point_en` for short labels and comparison summaries.
- `signals` can provide arrays of `names` and `cues` for topical routing. `related` contains the IDs of other relevant entries.
- `locators` gives exact `codes`, additional `names` and a list of bilingual search terms for each fact. Do not use individual serial numbers or customer information.
- `measures.scope` has one list per fact. An empty list denotes general applicability. Otherwise list the exact reference codes or use `["other"]` for supporting context about a different object.
- `measures.values` contains arrays of attribute, numerical string, unit, one-based fact number and exact reference. An empty reference denotes a value shared by every variant in the record.

Supported attributes include dimensions (`length`, `width`, `height`, `depth`, `thickness`, `diameter`, `heel`, `strap`, `drop`, `chain` in mm or cm), `mass` in g or kg, `capacity` in L, `slots` in count, `reserve` in h and `water` in m or bar. Do not use ranges, approximate values or measurements taken under different conditions. Keep strap length separate from strap drop. Water resistance values with different units are never subtracted.

## Train and reuse

```sh
python -m orbuybag.learn --catalog ../library.json --output ../my-model.obm
python -m orbuybag --catalog ../library.json --model ../my-model.obm --chat
```

Keep the model, original catalog and references together on a private device. After changing the training fields, train a new file and compare it with the old one before switching. Test questions that correct a previous answer or ask about an unlisted variant.
