# orbuybag

[中文说明](README.zh-CN.md) · [Build your own catalog](docs/catalog.md) · [Model card](docs/model-card.md) · [Contribute](CONTRIBUTING.md)

**An offline, bilingual assistant for looking closely at luxury goods.** Compare two pieces, follow up about the second one and find the evidence behind the reply. Start with Python 3.11 or newer. The text demo runs with the standard library and needs no account, accelerator or API key.

![Illustration of the English orbuybag desktop workspace](docs/layout-en.svg)

*Interface illustration. The desktop app is built with Tk. You can also run every text example in a terminal.*

## Ask your first question

[Download the source ZIP](https://github.com/xanthonylam-ctrl/orbuybag/archive/refs/heads/main.zip), extract it and open a terminal in the folder containing `start.cmd`. On Windows, double-click `start.cmd` for the desktop, or use `py -3` in place of `python`. Some systems use `python3`.

```sh
python -X utf8 -m orbuybag --demo --lang en
python -X utf8 -m orbuybag --chat --lang en
python -X utf8 -m orbuybag --gui --lang en
```

Try **How do I compare the corners of two soft leather totes?** A dip looks suspicious until you notice that one bag still has paper inside. Remove the paper, line up the bases, then turn both bags around. Does the dip follow the corner or the light?

The demo includes eight fictional situations, from satin shoes to a suitcase wheel. Use `/new` to clear a terminal conversation and `/exit` to quit. The desktop needs Tk and a display. The terminal works without either.

## Follow the user's order

```python
from orbuybag import create

with create(profile="text") as app:
    pair = app.ask("软皮提包底角凹陷和四轮箱触地检查，分别看什么？")
    follow = app.ask("What about the second one?", [], [pair])
    print(follow["answer"])
    print(follow["state"]["focus"])  # demo-luggage
```

You can switch languages mid-conversation. You choose which earlier replies to pass to `ask`. A turn returns plain text, source links, suggested questions, photo observations and a small state object bound to the current catalog.

## Train a small model locally

```sh
python -m orbuybag.learn --output sample.obm
python -m orbuybag --model sample.obm --ask "How do I compare the corners of two soft leather totes?" --json
python -m orbuybag --doctor
```

The text model learns categories, topics and cases from example questions and names. Its predictions help rank possible matches. The answer is assembled from the selected facts, instructions and limitations. The demo trains an ephemeral model in memory when you start it without `--model`. Use `--lexical` to skip training. The explicit trainer creates a new file and refuses to overwrite it.

For your own library, follow the [catalog format](docs/catalog.md). You can mark which sentences apply to each product reference, provide measurements and compare compatible units. A reference outside an indexed set prompts a check. Keep private catalogs and locally trained files outside any public repository.

## Match the device

| Profile | Pixel ceiling per photo | Intended use |
| --- | ---: | --- |
| `text` | No image decoding | Small machines and terminal chat |
| `lite` | 4 MP | One preview at a time |
| `standard` | 12 MP | Optional local CPU encoder |
| `performance` | 25 MP | Up to four CPU threads for that encoder |

`--profile auto` uses available memory and CPU capacity. A manual profile sets an upper bound. A drop in available memory can reduce the budget again before decoding. Unknown capacity defaults to lite. See the [model card](docs/model-card.md) for platform details.

### Optional photo tools

With compatible Pillow and NumPy installed, attach a still JPEG, PNG or WebP. Use files stored directly on a local drive. Avoid network mounts and cloud placeholders, including for catalogs and models. Each turn accepts up to six photos, at most 10 MiB each and 32 MiB together. The code checks file duplication, preview dimensions and extreme light or dark areas. These observations cannot establish authenticity.

```sh
python -m pip install ".[photos]"
python -m orbuybag --image example.jpg --ask "What pictures should I take of my shoes?"
```

Use your own file for `example.jpg`. Package installation can contact a package index. For offline installation, prepare compatible wheels separately. The running assistant makes no network requests and does not download models.

## What ships

- Source for the bilingual assistant, desktop, reference trainer, image input and optional encoder adapter.
- Eight original fictional cases, self-contained examples and tests.
- No pretrained weights, real product library, photos or hosted service.

This early developer release helps people check observations and organize questions. It cannot authenticate an item, quote live resale values, check inventory or make purchasing decisions on your behalf.

```sh
python -m unittest discover -s tests -v
```

Photo tests skip when the optional libraries are absent. If you contribute, use only fictional examples and synthetic images. See [CONTRIBUTING.md](CONTRIBUTING.md).

Released under [Apache-2.0](LICENSE). [Acknowledgements](NOTICE).
