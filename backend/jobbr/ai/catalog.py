"""Curated catalogue of openly licensed models that run under Ollama.

Licences were checked against each model's upstream model card when this list was written; licences can change
between releases, so the UI links to the upstream card and docs/licenses.md explains how to re-verify.
Models under non-commercial / custom "community" licences (e.g. Llama, Gemma, Qwen 2.5 3B/72B) are deliberately
left out of the recommended list.
"""
CATALOG = [
    # reasoning / writing
    {"name": "qwen3:4b", "role": "reason", "family": "Qwen 3", "license": "Apache-2.0", "size_gb": 2.6, "min_ram_gb": 8,
     "tier": "light", "url": "https://huggingface.co/Qwen/Qwen3-4B", "note": "Good default for laptops without a GPU."},
    {"name": "qwen3:8b", "role": "reason", "family": "Qwen 3", "license": "Apache-2.0", "size_gb": 5.2, "min_ram_gb": 16,
     "tier": "balanced", "url": "https://huggingface.co/Qwen/Qwen3-8B", "note": "Recommended balance of quality and speed."},
    {"name": "qwen3:14b", "role": "reason", "family": "Qwen 3", "license": "Apache-2.0", "size_gb": 9.3, "min_ram_gb": 24,
     "tier": "quality", "url": "https://huggingface.co/Qwen/Qwen3-14B", "note": "Best with a 12 GB+ GPU."},
    {"name": "qwen2.5:7b", "role": "reason", "family": "Qwen 2.5", "license": "Apache-2.0", "size_gb": 4.7, "min_ram_gb": 16,
     "tier": "balanced", "url": "https://huggingface.co/Qwen/Qwen2.5-7B-Instruct", "note": "Reliable structured (JSON) output."},
    {"name": "qwen2.5:1.5b", "role": "reason", "family": "Qwen 2.5", "license": "Apache-2.0", "size_gb": 1.0, "min_ram_gb": 4,
     "tier": "light", "url": "https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct", "note": "For very low-end machines; expect simpler writing."},
    {"name": "mistral:7b", "role": "reason", "family": "Mistral", "license": "Apache-2.0", "size_gb": 4.4, "min_ram_gb": 16,
     "tier": "balanced", "url": "https://huggingface.co/mistralai/Mistral-7B-Instruct-v0.3", "note": "Fluent prose for cover letters."},
    {"name": "mistral-nemo:12b", "role": "reason", "family": "Mistral", "license": "Apache-2.0", "size_gb": 7.1, "min_ram_gb": 24,
     "tier": "quality", "url": "https://huggingface.co/mistralai/Mistral-Nemo-Instruct-2407", "note": "Large context window."},
    {"name": "phi4-mini", "role": "reason", "family": "Phi-4", "license": "MIT", "size_gb": 2.5, "min_ram_gb": 8,
     "tier": "light", "url": "https://huggingface.co/microsoft/Phi-4-mini-instruct", "note": "Small and fast."},
    {"name": "granite3.3:8b", "role": "reason", "family": "IBM Granite", "license": "Apache-2.0", "size_gb": 4.9, "min_ram_gb": 16,
     "tier": "balanced", "url": "https://huggingface.co/ibm-granite/granite-3.3-8b-instruct", "note": "Enterprise-oriented instruct model."},
    # embeddings
    {"name": "bge-m3", "role": "embed", "family": "BGE", "license": "MIT", "size_gb": 1.2, "min_ram_gb": 4,
     "tier": "balanced", "url": "https://huggingface.co/BAAI/bge-m3", "note": "Multilingual BGE embeddings (recommended)."},
    {"name": "bge-large", "role": "embed", "family": "BGE", "license": "MIT", "size_gb": 0.67, "min_ram_gb": 4,
     "tier": "balanced", "url": "https://huggingface.co/BAAI/bge-large-en-v1.5", "note": "English BGE embeddings."},
    {"name": "all-minilm", "role": "embed", "family": "Sentence Transformers", "license": "Apache-2.0", "size_gb": 0.05,
     "min_ram_gb": 2, "tier": "light", "url": "https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2",
     "note": "Tiny Sentence-Transformers model for low-end machines."},
    {"name": "nomic-embed-text", "role": "embed", "family": "Nomic", "license": "Apache-2.0", "size_gb": 0.27, "min_ram_gb": 2,
     "tier": "light", "url": "https://huggingface.co/nomic-ai/nomic-embed-text-v1.5", "note": "Fast general-purpose embeddings."},
    # vision (optional: visual understanding of unusual application forms)
    {"name": "qwen2.5vl:7b", "role": "vision", "family": "Qwen 2.5 VL", "license": "Apache-2.0", "size_gb": 6.0, "min_ram_gb": 16,
     "tier": "quality", "url": "https://huggingface.co/Qwen/Qwen2.5-VL-7B-Instruct", "note": "Reads screenshots of application forms."},
    {"name": "granite3.2-vision", "role": "vision", "family": "IBM Granite", "license": "Apache-2.0", "size_gb": 2.4, "min_ram_gb": 8,
     "tier": "light", "url": "https://huggingface.co/ibm-granite/granite-vision-3.2-2b", "note": "Compact document-vision model."},
]


def recommend(ram_gb: float, has_gpu: bool) -> dict:
    tier = "light" if ram_gb < 12 else "balanced" if (ram_gb < 24 and not has_gpu) or ram_gb < 16 else "quality" if has_gpu else "balanced"
    pick = {"light": "qwen3:4b", "balanced": "qwen3:8b", "quality": "qwen3:14b"}[tier]
    return {"tier": tier, "reason": pick, "embed": "all-minilm" if tier == "light" else "bge-m3",
            "vision": "" if tier == "light" else "granite3.2-vision"}


def hardware() -> dict:
    import os
    import shutil

    ram = 0.0
    try:
        ram = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1e9
    except (ValueError, OSError, AttributeError):
        pass
    gpu = bool(shutil.which("nvidia-smi")) or os.path.exists("/dev/dri/renderD128") and os.uname().sysname == "Darwin"
    if os.uname().sysname == "Darwin" and os.uname().machine == "arm64":
        gpu = True
    return {"ram_gb": round(ram, 1), "cpus": os.cpu_count() or 1, "gpu": gpu}
