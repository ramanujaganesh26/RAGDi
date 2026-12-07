"""Generate SBOM and THIRD_PARTY_NOTICES.md from actual installed Python and Node packages."""
from __future__ import annotations

import importlib.metadata
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def collect_python_packages() -> list[dict[str, str]]:
    pkgs: list[dict[str, str]] = []
    seen: set[str] = set()
    for dist in importlib.metadata.distributions():
        name = dist.metadata.get("Name") or dist.name
        key = name.lower()
        if key in seen:
            continue
        seen.add(key)
        license_name = (
            dist.metadata.get("License-Expression")
            or dist.metadata.get("License")
            or "See package metadata"
        ).splitlines()[0][:120]
        pkgs.append(
            {
                "ecosystem": "pypi",
                "name": name,
                "version": dist.version,
                "license": license_name,
            }
        )
    return sorted(pkgs, key=lambda x: x["name"].lower())


def collect_npm_packages() -> list[dict[str, str]]:
    lock_path = ROOT / "frontend" / "package-lock.json"
    if not lock_path.exists():
        return []
    lock = json.loads(lock_path.read_text(encoding="utf-8"))
    packages = lock.get("packages", {})
    seen: set[str] = set()
    items: list[dict[str, str]] = []
    for pkg_path, meta in packages.items():
        if not pkg_path or not pkg_path.startswith("node_modules/"):
            continue
        name = pkg_path.split("node_modules/")[-1]
        if name in seen:
            continue
        seen.add(name)
        items.append(
            {
                "ecosystem": "npm",
                "name": name,
                "version": str(meta.get("version", "")),
                "license": str(meta.get("license", "See package.json")),
            }
        )
    return sorted(items, key=lambda x: x["name"].lower())


def main() -> None:
    py_pkgs = collect_python_packages()
    npm_pkgs = collect_npm_packages()

    sbom = {
        "bomFormat": "RAGDi-SBOM",
        "specVersion": "1.0",
        "project": "RAGDi",
        "version": "0.1.0",
        "counts": {
            "python_packages": len(py_pkgs),
            "npm_packages": len(npm_pkgs),
        },
        "components": py_pkgs + npm_pkgs,
    }
    sbom_path = ROOT / "evaluations" / "reports" / "sbom.json"
    sbom_path.parent.mkdir(parents=True, exist_ok=True)
    sbom_path.write_text(json.dumps(sbom, indent=2), encoding="utf-8")

    lines = [
        "# Third-Party Notices",
        "",
        "RAGDi original source code is licensed under the MIT License (`LICENSE`).",
        "The dependencies, models, fonts, and container images below retain their respective upstream licenses.",
        "",
        "## AI Models & Runtime Components",
        "- `BAAI/bge-small-en-v1.5`: MIT License (Hugging Face / BAAI)",
        "- `cross-encoder/ms-marco-MiniLM-L-6-v2`: Apache-2.0 License",
        "- `Ollama` runtime: MIT License (individual pulled model weights such as Qwen2.5 / Llama 3.1 carry their respective upstream model licenses; verify commercial terms before redistributing model weights)",
        "- `Tesseract OCR` / `Poppler` / `RapidOCR`: Apache-2.0 / GPLv2 (Poppler CLI tools invoked out-of-process in containers)",
        "- `Lucide React` icons: ISC License",
        "- `Inter` font: SIL Open Font License 1.1",
        "",
        f"## Python Dependencies ({len(py_pkgs)} installed distributions)",
        "| Package | Version | License |",
        "|---|---|---|",
    ]
    for p in py_pkgs[:60]:
        lines.append(f"| `{p['name']}` | `{p['version']}` | {p['license']} |")
    lines.append("")
    lines.append(f"*(Full {len(py_pkgs)} Python + {len(npm_pkgs)} npm inventory exported to `evaluations/reports/sbom.json`.)*")

    (ROOT / "THIRD_PARTY_NOTICES.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Generated SBOM ({len(py_pkgs)} PyPI, {len(npm_pkgs)} npm) and THIRD_PARTY_NOTICES.md")


if __name__ == "__main__":
    main()
