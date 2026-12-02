# HealthTrack AI

A small educational web app that turns a free-text symptom description into **three potential condition suggestions with model confidence scores**. It uses Gretel's mock symptom-to-diagnosis dataset and a TF-IDF + logistic regression classifier. Results can be saved in the current browser or downloaded as a PDF.

> **Educational use only.** This project is not a diagnosis tool. Its scores compare labels in a limited mock dataset; they do not measure a person's chance of having a condition. A healthcare professional can assess symptoms in context.

## Run the app

Python 3.10 or newer is recommended. The checked dataset snapshot and fitted model are included, so running the app does not need a Hugging Face account or a training step. The project was verified with Python 3.10.

```bash
cd HealthTrack-AI
uv venv --python 3.10
uv pip install -r requirements.txt --python .venv/bin/python
.venv/bin/python -m flask --app app run
```

Open <http://127.0.0.1:5000>. If you do not use [uv](https://docs.astral.sh/uv/), a standard Python virtual environment works:

```bash
python3.10 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
flask --app app run
```

The Flask development server is intended for a local demo. No production hosting or account system is included.

## Use the app

1. Enter at least one symptom in the text area and select **See potential conditions**.
2. Review the three ranked suggestions and their model confidence scores.
3. Select **Save result** to keep that result in **Saved results** on the current browser. You can delete it there.
4. Select **Download PDF report** to download the symptoms, three suggestions, scores, date, and explanatory note.

An empty or whitespace-only submission displays **“Please enter at least one symptom”**. Text with no terms recognized by the fitted TF-IDF vocabulary, or a prediction failure, displays **“Unable to predict conditions at this time”**. Unexpected failures are logged by the Flask server without logging the entered symptoms.

Saved history uses browser `localStorage`. It persists across browser sessions on that device, but it is not available in another browser and disappears if browser data is cleared. The server does not store a patient-history database. A PDF request sends the symptoms to the local Flask app so it can recompute the report.

### Example

Input:

> I have itchy skin, a red rash, and blisters

Output from the included model artifact:

| Potential condition | Model confidence |
| --- | ---: |
| Chicken pox | 42.9% |
| Impetigo | 21.4% |
| Psoriasis | 12.4% |

Only the top three of 22 labels are shown, so the displayed scores need not sum to 100%.

## Dataset and model

The checked-in data snapshots come from [Gretel's `symptom_to_diagnosis` dataset](https://huggingface.co/datasets/gretelai/symptom_to_diagnosis). Each example has `input_text` and `output_text`. The published dataset contains **1,065 descriptions across 22 labels** and has an Apache 2.0 license. [Data provenance, original file links, hashes, and license copy](data/SOURCE.md) are included. The app and training script work offline from those local snapshots, so a separate dataset-loading dependency is unnecessary.

Training is implemented in [scripts/train_model.py](scripts/train_model.py):

1. Combine Gretel's published train and test JSONL files, validate nonblank text and labels, and remove exact duplicates after case/punctuation normalization. Five rows are removed, leaving **1,060** examples.
2. Connect descriptions with token-set Jaccard similarity of at least **0.85** into groups. This is a reproducible near-duplicate screen, not a guarantee that every paraphrase is caught.
3. Use a seeded five-fold `StratifiedGroupKFold` to select a held-out fold with all 22 labels on both sides. The resulting split has **853 training** and **207 test** rows and **no shared similarity groups**.
4. On training data only, compare TF-IDF word unigrams and unigram/bigram features with logistic regression `C` values of `0.3`, `1`, `3`, `10`, and `30` using three grouped cross-validation folds. Prioritize mean top-three accuracy, then top-one accuracy, then log loss.
5. Fit the selected **unigram TF-IDF + logistic regression (`C=30`)** pipeline on all training rows and save it with `joblib`. The app loads that whole pipeline and uses `predict_proba` to rank labels.

To retrain and run the checks:

```bash
python -m pip install -r requirements-dev.txt
python -m scripts.train_model
python -m pytest -q
```

Or use `uv pip install -r requirements-dev.txt --python .venv/bin/python` and `.venv/bin/python` for both commands.

### Run evaluation separately in VS Code

Open the project folder in VS Code and open a **new integrated terminal**. You can leave the Flask app running in its own terminal. From the project root, run:

```bash
uv pip install -r requirements-dev.txt --python .venv/bin/python
.venv/bin/python -m scripts.evaluate_model
```

### Evaluation

Results from the included model artifact on the leakage-aware **207-row** test fold:

| Metric | Value |
| --- | ---: |
| Top-one accuracy | 93.2% |
| Top-three accuracy | 99.0% |
| Macro F1 | 0.923 |
| Weighted F1 | 0.930 |
| Multiclass log loss | 0.308 |
| Top-class expected calibration error, 10 bins | 0.119 |

Top-one accuracy means the first suggestion matched the mock label on **193 of 207** test examples. Top-three accuracy means the correct mock label appeared in the displayed list on **205 of 207** examples. Macro F1 treats each condition equally; weighted F1 accounts for how many test examples each condition has. Lower log loss and calibration error are better. Detailed per-condition precision, recall, F1, support, the data audit, and cross-validation results are in [artifacts/metrics.json](artifacts/metrics.json). Dengue, for example, has an F1 of **0.44 on six test examples**, so the overall accuracy hides uneven class results.

These metrics are **exploratory**. The data contains repeated patterns and LLM-rewritten descriptions; similarity grouping may miss paraphrases. The held-out results were inspected during development while expanding the model-setting search, so they are not a fresh external validation. The calibration error also shows the displayed percentages should not be treated as reliable clinical probabilities.

## Project structure

```text
app.py                    Flask entry point
healthtrack/web.py        Routes and exact error messages
healthtrack/predictor.py  Model loading, unknown-input gate, top-three ranking
healthtrack/report.py     PDF rendering
healthtrack/templates/    HTML pages
healthtrack/static/       Styles and browser history behavior
scripts/train_model.py    Data audit, grouped evaluation, model training
scripts/evaluate_model.py Separate evaluation of the saved model
data/                     Gretel JSONL snapshots, provenance, license
artifacts/                Fitted model and evaluation JSON
tests/                    Form, prediction, PDF, and split checks
```

The UI is rendered with Flask/Jinja and small vanilla JavaScript. PDF generation uses ReportLab. The model is loaded lazily, and a missing or failed artifact produces the specified prediction error instead of a server traceback shown to the user.

## Key decisions and limitations

- **Free text** matches the dataset's patient-style descriptions.
- **TF-IDF + logistic regression** is compact, fast to run locally, and supports ranked class scores without a deep learning service.
- **Grouped evaluation** reduces obvious duplicate leakage, while the audit and per-class report make the remaining limits visible.
- **Browser-local history** gives a clear save-and-return flow without storing symptoms in a server database. It is a prototype feature, not an account-backed medical record.
- **PDF download** provides a portable copy of the same result. It is regenerated from the submitted symptoms using the current model artifact.
- The app has no information about a person's history, examination, tests, or the prevalence of conditions. It cannot diagnose or rule out conditions.

## AI usage

I chose Gretel’s symptom_to_diagnosis dataset, TF-IDF + logistic regression, browser-saved results, and a downloadable PDF report. I tested the app locally.
OpenAI Codex wrote the application, training and evaluation code, tests, and documentation. Firecrawl helped review the dataset. 
