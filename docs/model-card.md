# orbuybag · Model card

[Quick start](../README.md) · [中文版](../README.zh-CN.md) · [Catalog format](catalog.md)

## Task

The public trainer learns a small supervised ranker for a bounded library of cases. The three outputs describe a category, a topic and a case. A separate retrieval layer weighs matching names, overlapping terms and those predictions. A renderer selects supplied content, shows qualifications and preserves the order of comparisons.

The ranker has no general text decoder. It cannot invent a new product specification, inspect a store or establish authenticity. A response can still retrieve a genuine sentence about the wrong item. Check its subject and conditions before relying on it.

## Training a model you can inspect

- Text features include individual Han characters, short character sequences, words, subwords and product codes. Normalization is for matching. The displayed strings come from the record.
- Each example becomes a sparse, normalized weighted vector. A trainable embedding table projects that vector into a shared hidden layer with a hyperbolic tangent activation. Three softmax heads share the hidden layer.
- Training uses a seeded shuffle, stochastic token dropout and a decreasing learning rate. Stored parameters use signed quantized values and scales. The file also contains feature names, a catalog digest and training information. The loader reconstructs labels from the matching catalog. Treat it as sensitive if it was trained on private data.
- `python -m orbuybag.learn --output sample.obm` defaults to 18 epochs and width 32. The in-memory demonstration uses 12 epochs and width 24. Training accepts 2–512 entries. Retrieval alone accepts 1–2048, subject to the file limit and available memory.
- The model checks the ordered training view of the catalog. Changing queries, names, aliases, labels or their order requires a new model. Editing factual text changes the conversation revision even when the training view stays unchanged.
- `--lexical` disables the learned ranker. Exact names, question matches, optional reference scopes and the other search rules remain active.

## Evaluation

Eight fictional cases and forty example questions come with the project. Tests cover reproducing those examples, local training, record order, mixed-language follow-ups, corrections, measurement comparison, unknown model numbers, resource selection and image decoding. Matching a training question measures basic functionality. It gives no estimate of real-world precision.

For a new library, reserve whole product families and independently authored conversations before training. Report exact reference errors, incorrect substitutions, unsupported claims, refusals, correct answers, missing conditions and follow-up accuracy separately. Include confusingly similar names, reversed comparisons and corrections. Keep photo checks separate from product knowledge.

## Local resources

The default policy subtracts a reserve of 384 MiB from available physical memory. It also subtracts a reserve of 512 MiB from available commit capacity where that second measurement exists. The smaller known remainder controls routing.

| Remainder | Upper profile |
| --- | --- |
| Below 200 MiB | Text only |
| Unknown or below 1120 MiB, or 32-bit interpreter | Lite when text-only mode has not already been selected |
| At least 1120 MiB | Standard |
| At least 3000 MiB and six available logical CPUs | Performance |

Run `python -m orbuybag --doctor` to see the estimate and discovered modules. They are hints, not guarantees of loadability. A caller can raise reserves with `create(reserve=(physical_mib, commit_mib))`. The program does not allocate a GPU. A lower requested profile limits resource use. Photo work is sequential.

Windows uses available physical and commit memory. Linux checks available memory and visible cgroup limits, including visible ancestors in common layouts. On macOS the optional `mac` extra supplies psutil. Without a reliable reading, choose a lower profile if needed. Resource profiles have synthetic boundary tests. This release was exercised locally on Windows with Python 3.12. Tests of individual policies do not certify hardware, macOS or Linux.

## Images and data flow

Text mode needs no third-party packages. Optional photo mode needs NumPy and Pillow. The assistant inspects only bytes passed to the current turn and works with an upright preview. Near-white areas can be white backgrounds. Near-black areas can be dark materials. File equality does not establish product identity.

The optional CPU adapter targets the [ONNX conversion](https://huggingface.co/onnx-community/siglip2-base-patch16-224-ONNX/tree/dedd1e35000301332db9d8d769b3c0f9d5af72ad) of [Google SigLIP 2 Base](https://huggingface.co/google/siglip2-base-patch16-224). It checks the expected local graph before loading it with ONNX Runtime. No model is fetched. A compatible local file can be specified with `--vision-model`. The encoder provides features, with no labels for product identity. No proprietary classifiers are included.

The built-in assistant runs locally. The desktop keeps in-memory chats, drafts and a limited set of previews until cleared or closed. Copying text puts it on the system clipboard. Choose only material you are allowed to use. Source URLs are displayed as references. Check them independently. Custom code, system services and external programs have their own data policies.
