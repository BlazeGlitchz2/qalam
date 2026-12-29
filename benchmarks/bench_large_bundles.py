"""Benchmark qalam hot paths on large localization bundles (10k+ keys) and project trees."""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

# Allow running directly from repo root without installing
_REPO_ROOT = Path(__file__).resolve().parent.parent
_SRC_DIR = _REPO_ROOT / "src"
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from qalam import (  # noqa: E402
    audit_css,
    audit_locale_pair,
    audit_po_catalog,
    check_bidi_safety,
    parse_po,
    profile_scripts,
)
from qalam.cli import main as cli_main  # noqa: E402


def build_json_bundle(
    num_keys: int,
    *,
    lang: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Build deterministic nested source (en) and target bundles with >= num_keys entries."""
    source: dict[str, Any] = {}
    target: dict[str, Any] = {}
    modules = 20
    per_module = max(1, num_keys // modules)

    for mod_idx in range(modules):
        src_mod: dict[str, Any] = {}
        tgt_mod: dict[str, Any] = {}
        for item_idx in range(per_module):
            key = f"msg_{item_idx}"
            if item_idx % 25 == 0:
                src_mod[key] = {
                    "one": "1 clinic item for {user}",
                    "other": "{count} clinic items for {user}",
                }
                if lang == "ar":
                    tgt_mod[key] = {
                        "zero": "لا توجد عناصر للعيادة لـ {user}",
                        "one": "عنصر واحد للعيادة لـ {user}",
                        "two": "عنصران للعيادة لـ {user}",
                        "few": "{count} عناصر للعيادة لـ {user}",
                        "many": "{count} عنصرا للعيادة لـ {user}",
                        "other": "{count} عنصر للعيادة لـ {user}",
                    }
                elif lang == "fr":
                    tgt_mod[key] = {
                        "one": "{count} element clinique pour {user}",
                        "many": "{count} d'elements cliniques pour {user}",
                        "other": "{count} elements cliniques pour {user}",
                    }
                else:
                    tgt_mod[key] = {
                        "one": "1 የክሊኒክ መዝገብ ለ {user}",
                        "other": "{count} የክሊኒክ መዝገቦች ለ {user}",
                    }
            else:
                src_mod[key] = f"Patient record #{item_idx} updated by {{user}} at {{time}}"
                if lang == "ar":
                    tgt_mod[key] = f"تم تحديث سجل المريض رقم {item_idx} بواسطة {{user}} في {{time}}"
                elif lang == "fr":
                    tgt_mod[key] = (
                        f"Dossier patient n°{item_idx} mis à jour par {{user}} à {{time}}"
                    )
                else:
                    tgt_mod[key] = f"የታካሚ መዝገብ ቁጥር {item_idx} በ {{user}} በ {{time}} ተዘምኗል።"
        source[f"module_{mod_idx}"] = src_mod
        target[f"module_{mod_idx}"] = tgt_mod
    return source, target


def build_po_bundle(num_entries: int) -> tuple[str, str]:
    """Build deterministic .pot and Arabic .po texts with ``num_entries`` entries."""
    pot_lines = [
        'msgid ""',
        'msgstr ""',
        '"Content-Type: text/plain; charset=UTF-8\\n"',
        "",
    ]
    po_lines = [
        'msgid ""',
        'msgstr ""',
        '"Language: ar\\n"',
        '"Plural-Forms: nplurals=6; plural=(n==0 ? 0 : n==1 ? 1 : n==2 ? 2 : '
        'n%100>=3 && n%100<=10 ? 3 : n%100>=11 ? 4 : 5);\\n"',
        '"Content-Type: text/plain; charset=UTF-8\\n"',
        "",
    ]

    for idx in range(num_entries):
        if idx % 20 == 0:
            pot_lines.extend(
                [
                    f'msgid "{idx} appointment scheduled for {{name}}"',
                    f'msgid_plural "{idx} appointments scheduled for {{name}}"',
                    'msgstr[0] ""',
                    'msgstr[1] ""',
                    "",
                ]
            )
            po_lines.extend(
                [
                    f'msgid "{idx} appointment scheduled for {{name}}"',
                    f'msgid_plural "{idx} appointments scheduled for {{name}}"',
                    'msgstr[0] "لا توجد مواعيد محجوزة لـ {name}"',
                    'msgstr[1] "موعد واحد محجوز لـ {name}"',
                    'msgstr[2] "موعدان محجوزان لـ {name}"',
                    f'msgstr[3] "{idx} مواعيد محجوزة لـ {{name}}"',
                    f'msgstr[4] "{idx} موعدا محجوزا لـ {{name}}"',
                    f'msgstr[5] "{idx} موعد محجوز لـ {{name}}"',
                    "",
                ]
            )
        else:
            pot_lines.extend(
                [
                    f'msgid "Clinic alert {idx}: contact {{phone}}"',
                    'msgstr ""',
                    "",
                ]
            )
            po_lines.extend(
                [
                    f'msgid "Clinic alert {idx}: contact {{phone}}"',
                    f'msgstr "تنبيه العيادة {idx}: تواصل مع {{phone}}"',
                    "",
                ]
            )

    return "\n".join(pot_lines), "\n".join(po_lines)


def build_large_css(lines: int) -> str:
    """Build a realistic stylesheet with ``lines`` rule lines."""
    blocks: list[str] = ["/* Generated RTL benchmark stylesheet */\n"]
    for idx in range(lines // 4):
        blocks.append(
            f".card-{idx} {{\n"
            f"  margin-inline-start: 1rem;\n"
            f"  padding-inline-end: {idx % 16}px;\n"
            f"}}\n"
        )
    return "".join(blocks)


def _measure(label: str, fn: Any, iterations: int = 1) -> tuple[str, float, Any]:
    start = time.perf_counter()
    result = None
    for _ in range(iterations):
        result = fn()
    elapsed_ms = (time.perf_counter() - start) * 1000.0
    print(f"{label:<46s} {elapsed_ms:8.2f} ms")
    return label, elapsed_ms, result


def run_benchmarks(num_keys: int = 12_000) -> dict[str, float]:
    """Run all benchmark workloads and return elapsed milliseconds by workload."""
    results: dict[str, float] = {}

    src_ar, tgt_ar = build_json_bundle(num_keys, lang="ar")
    _, tgt_am = build_json_bundle(num_keys, lang="am")
    _, tgt_fr = build_json_bundle(num_keys, lang="fr")
    pot_text, po_text = build_po_bundle(10_000)
    css_text = build_large_css(10_000)
    bidi_strings = [
        f"رسالة رقم {idx}: زر https://example.org/{idx} أو اتصل {{phone}}" for idx in range(10_000)
    ]
    large_doc = "\n".join(bidi_strings)

    print(f"Running qalam benchmarks (JSON keys={num_keys}, PO entries=10000, CSS lines=10000)")
    print("-" * 60)

    _, ms, _ = _measure(
        f"audit_locale_pair (en->ar, {num_keys} keys)",
        lambda: audit_locale_pair(src_ar, tgt_ar, target_lang="ar"),
    )
    results["json_ar"] = ms

    _, ms, _ = _measure(
        f"audit_locale_pair (en->am, {num_keys} keys)",
        lambda: audit_locale_pair(src_ar, tgt_am, target_lang="am"),
    )
    results["json_am"] = ms

    _, ms, _ = _measure(
        f"audit_locale_pair (en->fr, {num_keys} keys)",
        lambda: audit_locale_pair(src_ar, tgt_fr, target_lang="fr"),
    )
    results["json_fr"] = ms

    _, ms, catalogs = _measure(
        "parse_po (10k pot + 10k ar.po)",
        lambda: (parse_po(pot_text), parse_po(po_text)),
    )
    results["parse_po"] = ms

    pot_cat, po_cat = catalogs
    _, ms, _ = _measure(
        "audit_po_catalog (10k ar.po vs pot)",
        lambda: audit_po_catalog(po_cat, source=pot_cat, target_lang="ar"),
    )
    results["audit_po"] = ms

    _, ms, _ = _measure(
        "check_bidi_safety (10k strings)",
        lambda: [check_bidi_safety(s) for s in bidi_strings],
    )
    results["bidi_10k"] = ms

    _, ms, _ = _measure(
        "profile_scripts (600KB mixed text)",
        lambda: profile_scripts(large_doc),
    )
    results["profile_scripts"] = ms

    _, ms, _ = _measure(
        "audit_css (10k lines)",
        lambda: audit_css(css_text, filename="app.css"),
    )
    results["audit_css"] = ms

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for i in range(40):
            (root / f"style_{i}.css").write_text(
                ".box { margin-inline-start: 8px; text-align: start; }\n",
                encoding="utf-8",
            )
            (root / f"page_{i}.html").write_text(
                '<html lang="ar" dir="rtl"><body>مرحبا</body></html>\n',
                encoding="utf-8",
            )
            (root / f"locale_{i}.json").write_text(
                json.dumps({"hello": "مرحبا", "count": f"{i}"}, ensure_ascii=False),
                encoding="utf-8",
            )
            (root / f"app_{i}.py").write_text(
                '"""Clean ASCII Python module."""\nVALUE = 42\n',
                encoding="utf-8",
            )

        def _run_scan() -> int:
            with contextlib.redirect_stdout(io.StringIO()):
                return cli_main(["scan", "--json", str(root)])

        _, ms, _ = _measure(
            "cli scan (160 files: css/html/json/py)",
            _run_scan,
        )
        results["cli_scan"] = ms

    total_ms = sum(results.values())
    print("-" * 60)
    print(f"{'TOTAL':<46s} {total_ms:8.2f} ms")
    results["total"] = total_ms
    return results


def main() -> int:
    """CLI entry point for benchmark runner."""
    parser = argparse.ArgumentParser(description="Benchmark qalam on large bundles.")
    parser.add_argument("--keys", type=int, default=12_000, help="JSON bundle key count.")
    args = parser.parse_args()
    run_benchmarks(num_keys=args.keys)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
