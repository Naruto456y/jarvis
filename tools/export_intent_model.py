"""Скачать cointegrated/rubert-tiny2 (MIT) и перегнать в ONNX для intent.py.

    python tools/export_intent_model.py

Нужны torch и transformers (есть в requirements-full). Результат: models/intent/.
"""
import os
import shutil
import tempfile
from pathlib import Path

os.environ.setdefault("USE_TF", "0")       # иначе transformers тянет TensorFlow

OUT = Path(__file__).resolve().parent.parent / "models" / "intent"


def main():
    import torch
    from huggingface_hub import snapshot_download
    from transformers import AutoModel

    with tempfile.TemporaryDirectory() as tmp:
        src = snapshot_download("cointegrated/rubert-tiny2", local_dir=tmp,
                                allow_patterns=["*.json", "*.txt", "model.safetensors", "README.md"])
        model = AutoModel.from_pretrained(src, use_safetensors=True).eval()
        OUT.mkdir(parents=True, exist_ok=True)
        ids = torch.ones(1, 8, dtype=torch.long)
        names = ["input_ids", "attention_mask", "token_type_ids", "last_hidden_state"]
        torch.onnx.export(model, (ids, torch.ones_like(ids), torch.zeros_like(ids)),
                          str(OUT / "model.onnx"), input_names=names[:3], output_names=names[3:],
                          dynamic_axes={n: {0: "b", 1: "s"} for n in names},
                          opset_version=17, dynamo=False)
        for f in ("tokenizer.json", "config.json", "README.md"):
            shutil.copy(Path(src) / f, OUT / f)
    print(f"Готово: {OUT}")


if __name__ == "__main__":
    main()
