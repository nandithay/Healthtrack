# Gretel symptom-to-diagnosis data

The two JSONL files in this directory are snapshots of [Gretel's `symptom_to_diagnosis` dataset](https://huggingface.co/datasets/gretelai/symptom_to_diagnosis). They are distributed for this educational prototype under the dataset card's Apache 2.0 license; a copy is in [LICENSE-2.0.txt](LICENSE-2.0.txt).

| Local file | Upstream file | SHA-256 |
| --- | --- | --- |
| `source_train.jsonl` | [train.jsonl](https://huggingface.co/datasets/gretelai/symptom_to_diagnosis/raw/main/train.jsonl) | `9b8ff27dab30cdeb194d6581dcebffe0d91e21921f974f091736c1f25cad283c` |
| `source_test.jsonl` | [test.jsonl](https://huggingface.co/datasets/gretelai/symptom_to_diagnosis/raw/main/test.jsonl) | `7581c68031d7433fcce22c9aac08f35595b67402ceef92a7dd7336207f3b6195` |

The dataset card says these descriptions were adapted from [Symptom2Disease](https://www.kaggle.com/datasets/niyarrbarman/symptom2disease), filtered, and rewritten using an LLM. The training script combines the two published files, removes exact duplicate descriptions, groups highly similar descriptions, and creates a fresh leakage-aware train/test split. See `artifacts/metrics.json` for the resulting audit and evaluation.

This is mock/educational data. It is not a source of clinical probability estimates.
