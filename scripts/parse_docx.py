#!/usr/bin/env python3
"""
parse_docx.py — Step 1 of paper2post pipeline.

Usage:
    python parse_docx.py <input.docx|input.pdf|input.md> <work_dir>

Outputs:
    <work_dir>/parsed.md
    <work_dir>/images/image-XXX.png ...
    <work_dir>/manifest.json
"""
import json
import os
import re
import shutil
import sys
import zipfile
from pathlib import Path


def extract_images_from_docx(docx_path: Path, images_dir: Path):
    """Extract media images from docx (which is a zip)."""
    images_dir.mkdir(parents=True, exist_ok=True)
    image_files = []
    with zipfile.ZipFile(docx_path, "r") as z:
        media = sorted(n for n in z.namelist() if n.startswith("word/media/"))
        for idx, name in enumerate(media, 1):
            ext = Path(name).suffix.lower() or ".png"
            out = images_dir / f"image-{idx:03d}{ext}"
            with z.open(name) as src, open(out, "wb") as dst:
                shutil.copyfileobj(src, dst)
            image_files.append(out.name)
    return image_files


def _markitdown_usable() -> bool:
    """Microsoft markitdown requires Python >= 3.10. The PyPI placeholder 0.0.1a1
    on older Python lacks `MarkItDown` class — detect and skip."""
    try:
        import markitdown  # type: ignore
        return hasattr(markitdown, "MarkItDown")
    except Exception:
        return False


def _docx_to_md_via_python_docx(docx_path: Path) -> str:
    """Stable fallback for Python 3.9. Renders headings, paragraphs, tables, and
    image placeholders into markdown."""
    from docx import Document  # type: ignore
    doc = Document(str(docx_path))
    out = []
    img_counter = [0]

    def _render_para(p):
        text = p.text.strip()
        style = (p.style.name or "").lower() if p.style else ""
        if "heading 1" in style:
            return f"# {text}" if text else ""
        if "heading 2" in style:
            return f"## {text}" if text else ""
        if "heading 3" in style:
            return f"### {text}" if text else ""
        # detect images embedded in runs via blip relationships
        has_image = any("graphic" in r.element.xml for r in p.runs) if p.runs else False
        if has_image:
            img_counter[0] += 1
            placeholder = f"![](./images/image-{img_counter[0]:03d}.png)"
            return (text + "\n\n" + placeholder) if text else placeholder
        return text

    for block in doc.element.body.iter():
        tag = block.tag.split("}")[-1]
        if tag == "p":
            from docx.text.paragraph import Paragraph
            rendered = _render_para(Paragraph(block, doc))
            if rendered:
                out.append(rendered)
        elif tag == "tbl":
            from docx.table import Table
            tbl = Table(block, doc)
            rows = []
            for r_idx, row in enumerate(tbl.rows):
                cells = [c.text.replace("\n", " ").strip() for c in row.cells]
                rows.append("| " + " | ".join(cells) + " |")
                if r_idx == 0:
                    rows.append("| " + " | ".join(["---"] * len(cells)) + " |")
            if rows:
                out.append("\n".join(rows))
    return "\n\n".join(out)


def docx_to_md(docx_path: Path, md_out: Path) -> str:
    """Convert docx to markdown. Prefer markitdown (newer Python), fallback to python-docx."""
    text = None
    if _markitdown_usable():
        try:
            from markitdown import MarkItDown  # type: ignore
            text = MarkItDown().convert(str(docx_path)).text_content
        except Exception as e:
            print(f"[warn] markitdown convert failed ({e}); falling back", file=sys.stderr)
    if text is None:
        try:
            text = _docx_to_md_via_python_docx(docx_path)
        except Exception as e:
            raise RuntimeError(f"docx parse failed via python-docx: {e}")
    md_out.write_text(text, encoding="utf-8")
    return text


def build_manifest(md_text: str, image_files: list, work_dir: Path) -> dict:
    """Map each image to its position in document (paragraph index after which it appears)."""
    paragraphs = [p for p in md_text.split("\n\n") if p.strip()]
    items = []
    for idx, fname in enumerate(image_files, 1):
        approx_pos = int((idx / max(len(image_files), 1)) * len(paragraphs))
        section = "intro" if approx_pos < len(paragraphs) * 0.2 else \
                  "method" if approx_pos < len(paragraphs) * 0.5 else \
                  "results" if approx_pos < len(paragraphs) * 0.85 else "appendix"
        items.append({
            "file": fname,
            "doc_para_index": approx_pos,
            "rough_section": section,
            "abs_path": str((work_dir / "images" / fname).resolve()),
        })
    return {"images": items, "total_paragraphs": len(paragraphs)}


def handle_md_input(md_path: Path, work_dir: Path) -> tuple:
    """User already has .md and _images/ folder."""
    parsed = work_dir / "parsed.md"
    parsed.write_text(md_path.read_text(encoding="utf-8"), encoding="utf-8")
    candidate_dirs = [
        md_path.parent / f"{md_path.stem}_images",
        md_path.parent / f"{md_path.stem}_image",
        md_path.parent / "images",
    ]
    images_dir = work_dir / "images"
    images_dir.mkdir(parents=True, exist_ok=True)
    image_files = []
    for cand in candidate_dirs:
        if cand.exists() and cand.is_dir():
            for img in sorted(cand.iterdir()):
                if img.suffix.lower() in {".png", ".jpg", ".jpeg", ".gif", ".webp"}:
                    target = images_dir / img.name
                    shutil.copy(img, target)
                    image_files.append(img.name)
            break
    return parsed.read_text(encoding="utf-8"), image_files


def main():
    if len(sys.argv) < 3:
        print("Usage: parse_docx.py <input> <work_dir>", file=sys.stderr)
        sys.exit(1)
    input_path = Path(sys.argv[1]).expanduser().resolve()
    work_dir = Path(sys.argv[2]).expanduser().resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    if not input_path.exists():
        print(f"[error] input not found: {input_path}", file=sys.stderr)
        sys.exit(2)

    images_dir = work_dir / "images"
    md_out = work_dir / "parsed.md"

    suffix = input_path.suffix.lower()
    if suffix == ".md":
        md_text, image_files = handle_md_input(input_path, work_dir)
    elif suffix == ".docx":
        image_files = extract_images_from_docx(input_path, images_dir)
        md_text = docx_to_md(input_path, md_out)
    elif suffix == ".pdf":
        try:
            from markitdown import MarkItDown  # type: ignore
            md = MarkItDown()
            md_text = md.convert(str(input_path)).text_content
            md_out.write_text(md_text, encoding="utf-8")
            image_files = []
            print("[warn] PDF image extraction not implemented; only text parsed", file=sys.stderr)
        except Exception as e:
            raise RuntimeError(f"PDF parse failed: {e}")
    else:
        print(f"[error] unsupported input type: {suffix}", file=sys.stderr)
        sys.exit(3)

    manifest = build_manifest(md_text, image_files, work_dir)
    manifest["source"] = str(input_path)
    manifest["slug"] = input_path.stem
    (work_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"[ok] parsed: {len(md_text)} chars, {len(image_files)} images")
    print(f"[ok] work_dir: {work_dir}")


if __name__ == "__main__":
    main()
