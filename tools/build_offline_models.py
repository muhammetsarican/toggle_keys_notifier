"""Build the offline translation models and their manifest (see offline_models.json).

Each OPUS-MT model (Helsinki-NLP on Hugging Face) is converted to CTranslate2 with int8 weights
(about a quarter of the original size, and fast on a CPU), packed as <name>.tar.gz with its
SentencePiece files, and listed with its size and SHA-256 in offline-models.json. The app
downloads these files from the GitHub release named in offline_models.json and checks them
against the manifest.

Weights are never unpickled with code execution allowed: Hugging Face's safetensors or
zip-format PyTorch files are loaded safely (weights_only); for the older models whose PyTorch
file is in the legacy pickle format, the original Marian weights (numpy .npz) linked from the
model card are converted instead.

Run by .github/workflows/offline-models.yml. To run it yourself (needs a few GB of disk):
    python -m venv /tmp/ct2 && /tmp/ct2/bin/pip install torch --index-url https://download.pytorch.org/whl/cpu
    /tmp/ct2/bin/pip install ctranslate2 transformers sentencepiece huggingface_hub
    /tmp/ct2/bin/python tools/build_offline_models.py --out dist/offline-models [--only opus-mt-tc-big-en-tr ...]
With --only, the models are added to the manifest already in --out.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import tarfile
import tempfile
import urllib.request
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CATALOG = os.path.join(ROOT, "offline_models.json")
ORGANISATION = "Helsinki-NLP"
FORMAT = 1
SMOKE_TEST = "Hello, how are you today?"


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def folder_size(path):
    return sum(os.path.getsize(os.path.join(d, f)) for d, _, files in os.walk(path) for f in files)


def prefixes(catalog, name):
    return sorted({d["prefix"] for d in catalog["directions"].values() if d["model"] == name and d.get("prefix")})


def zip_format(repo, revision, filename):
    """True if the PyTorch file is in the zip format (loaded safely, weights_only), False for the
    legacy pickle format. Reads only its first bytes."""
    from huggingface_hub import hf_hub_url

    request = urllib.request.Request(hf_hub_url(repo, filename, revision=revision), headers={"Range": "bytes=0-3"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read(4) == b"PK\x03\x04"


def convert_from_marian(repo, revision, work_dir, model_dir):
    """Convert the original Marian model (numpy .npz) linked from the model card."""
    import ctranslate2
    from huggingface_hub import hf_hub_download

    with open(hf_hub_download(repo, "README.md", revision=revision, cache_dir=os.path.join(work_dir, "hf")),
              encoding="utf-8") as f:
        links = list(dict.fromkeys(re.findall(r"https://object\.pouta\.csc\.fi/[^)\s\]]+\.zip", f.read())))
    if len(links) != 1:
        sys.exit(f"{repo}: expected one original Marian model link in the model card, found {links}")
    print(f"    legacy PyTorch file; converting the original Marian model {links[0]}", flush=True)
    archive = os.path.join(work_dir, "marian.zip")
    with urllib.request.urlopen(links[0], timeout=60) as response, open(archive, "wb") as f:
        shutil.copyfileobj(response, f, 1 << 20)
    marian_dir = os.path.join(work_dir, "marian")
    with zipfile.ZipFile(archive) as z:
        z.extractall(marian_dir)
    os.remove(archive)
    ctranslate2.converters.OpusMTConverter(marian_dir).convert(model_dir, quantization="int8", force=True)
    return marian_dir


def build(name, catalog, out_dir, work_dir):
    import ctranslate2
    import sentencepiece
    from huggingface_hub import model_info, snapshot_download

    repo = f"{ORGANISATION}/{name}"
    info = model_info(repo)
    licence = (info.card_data or {}).get("license") or "see the model card"
    print(f"==> {repo} @ {info.sha[:10]} ({licence})", flush=True)
    files = {s.rfilename for s in info.siblings or []}
    weights = "model.safetensors" if "model.safetensors" in files else "pytorch_model.bin"  # not both
    model_dir = os.path.join(work_dir, name)
    if weights == "pytorch_model.bin" and not zip_format(repo, info.sha, weights):
        spm_dir = convert_from_marian(repo, info.sha, work_dir, model_dir)
    else:
        source = snapshot_download(repo, revision=info.sha, cache_dir=os.path.join(work_dir, "hf"),
                                   allow_patterns=["*.json", "*.spm", weights])
        ctranslate2.converters.TransformersConverter(source).convert(model_dir, quantization="int8", force=True)
        spm_dir = source
    for spm in ("source.spm", "target.spm"):
        shutil.copy(os.path.join(spm_dir, spm), os.path.join(model_dir, spm))
    shutil.rmtree(os.path.join(work_dir, "marian"), ignore_errors=True)
    with open(os.path.join(model_dir, "config.json"), encoding="utf-8") as f:
        eos = [] if json.load(f).get("add_source_eos") else ["</s>"]  # the app does the same

    # Models with several target languages need their language token in the source vocabulary.
    vocabulary_file = next(os.path.join(model_dir, f) for f in ("shared_vocabulary.json", "source_vocabulary.json")
                           if os.path.exists(os.path.join(model_dir, f)))
    with open(vocabulary_file, encoding="utf-8") as f:
        vocabulary = set(json.load(f))
    missing = [p for p in prefixes(catalog, name) if p not in vocabulary]
    if missing:
        sys.exit(f"{name}: language token(s) {missing} are not in the model's vocabulary")

    # Smoke test: the converted model must translate.
    translator = ctranslate2.Translator(model_dir, device="cpu", compute_type="int8")
    sp_source = sentencepiece.SentencePieceProcessor(model_file=os.path.join(model_dir, "source.spm"))
    sp_target = sentencepiece.SentencePieceProcessor(model_file=os.path.join(model_dir, "target.spm"))
    for prefix in prefixes(catalog, name) or [None]:
        tokens = ([prefix] if prefix else []) + sp_source.encode(SMOKE_TEST, out_type=str) + eos
        result = sp_target.decode(translator.translate_batch([tokens], beam_size=4)[0].hypotheses[0])
        print(f"    {prefix or ''} {SMOKE_TEST!r} -> {result!r}", flush=True)
        if not result.strip():
            sys.exit(f"{name}: the converted model returned an empty translation")
    del translator

    url = f"https://huggingface.co/{repo}/tree/{info.sha}"
    with open(os.path.join(model_dir, "MODEL_INFO.txt"), "w", encoding="utf-8") as f:
        f.write(f"{name}: OPUS-MT translation model by the Language Technology Research Group at the\n"
                f"University of Helsinki (Tiedemann & Thottingal, 2020; https://github.com/Helsinki-NLP/Opus-MT).\n"
                f"Source: {url}\nLicense: {licence}\n"
                f"Changes: converted to CTranslate2 with int8 weights (ctranslate2 {ctranslate2.__version__}).\n")

    archive = os.path.join(out_dir, f"{name}.tar.gz")
    with tarfile.open(archive, "w:gz") as tar:
        for file in sorted(os.listdir(model_dir)):
            tar.add(os.path.join(model_dir, file), arcname=file)
    entry = {"file": os.path.basename(archive), "size": os.path.getsize(archive), "sha256": sha256(archive),
             "unpacked_size": folder_size(model_dir), "license": licence, "source": url}
    shutil.rmtree(model_dir)
    shutil.rmtree(os.path.join(work_dir, "hf"), ignore_errors=True)
    print(f"    {entry['file']}: {entry['size'] / 1e6:.0f} MB", flush=True)
    return entry


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--out", required=True, help="folder for the .tar.gz files and the manifest")
    parser.add_argument("--only", nargs="+", metavar="NAME", help="build only these models")
    args = parser.parse_args()

    with open(CATALOG, encoding="utf-8") as f:
        catalog = json.load(f)
    names = sorted({d["model"] for d in catalog["directions"].values()})
    if args.only:
        unknown = set(args.only) - set(names)
        if unknown:
            sys.exit(f"not in offline_models.json: {', '.join(sorted(unknown))}")
        names = [n for n in names if n in args.only]

    os.makedirs(args.out, exist_ok=True)
    manifest_path = os.path.join(args.out, catalog["manifest"])
    manifest = {"format": FORMAT, "models": {}}
    if args.only and os.path.exists(manifest_path):
        with open(manifest_path, encoding="utf-8") as f:
            manifest = json.load(f)
    with tempfile.TemporaryDirectory(prefix="offline-models-") as work_dir:
        for name in names:
            manifest["models"][name] = build(name, catalog, args.out, work_dir)
            with open(manifest_path, "w", encoding="utf-8") as f:
                json.dump(manifest, f, indent=2, sort_keys=True)
    print(f"==> {len(names)} model(s), manifest: {manifest_path}")


if __name__ == "__main__":
    main()
