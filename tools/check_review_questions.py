#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_review_questions.py — cổng kiểm mục `## Câu hỏi ôn tập` trong lesson.md.

Kiểm (bài ĐÃ có mục; bài chưa backfill chỉ đếm, KHÔNG fail):
  - 2–5 câu.
  - Mỗi câu có đúng một nhãn loại: `[Hình ảnh]` / `[Thực hành]` / `[Cơ chế]`.
  - Mỗi câu có `- **Đáp án:**` không rỗng.
  - Câu `[Hình ảnh]` phải trỏ file ảnh tồn tại trong `<slug>/images/`.
  - Ít nhất 1 câu `[Thực hành]` hoặc `[Cơ chế]`.
  - Cảnh báo (không fail): bài có ảnh nhưng không có câu `[Hình ảnh]`; đánh số câu không liên tiếp.

Dùng:
    python3 tools/check_review_questions.py                 # toàn repo, thiếu mục = chưa backfill
    python3 tools/check_review_questions.py --strict 2324   # bài mới: BẮT BUỘC có mục
    python3 tools/check_review_questions.py --strict        # toàn repo phải có mục (Phase 2 xong)
Exit 0 = PASS; 1 = có lỗi định dạng/nội dung.
"""
import argparse
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from build_lesson_pages import split_frontmatter, split_review_section  # noqa: E402

LESSON_RE = re.compile(r"^(\d{3,4})-(.+)$")
IMG_REF_RE = re.compile(r"images/[^)\s`\"']+\.(?:jpg|jpeg|png|webp|gif)", re.I)


def lessons():
    out = []
    for d in sorted(os.listdir(ROOT)):
        if LESSON_RE.match(d) and os.path.isdir(os.path.join(ROOT, d)):
            if os.path.exists(os.path.join(ROOT, d, "lesson.md")):
                out.append((LESSON_RE.match(d).group(1), d))
    return out


def check_one(uid, slug, strict=False):
    errs, warns = [], []
    lp = os.path.join(ROOT, slug, "lesson.md")
    with open(lp, encoding="utf-8") as f:
        text = f.read()
    body = split_frontmatter(text)[1]
    clean, qs = split_review_section(body)
    if not qs:
        if strict:
            errs.append(f"{slug}: thiếu mục '## Câu hỏi ôn tập' (bắt buộc với bài mới)")
        return errs, warns, False

    n = len(qs)
    if n < 2 or n > 5:
        errs.append(f"{slug}: {n} câu (yêu cầu 2–5)")
    nums = [q["n"] for q in qs]
    if nums != list(range(1, n + 1)):
        warns.append(f"{slug}: đánh số câu {nums} (nên 1..{n})")

    has_reasoning = False
    has_image = False
    for i, q in enumerate(qs, 1):
        tag = f"{slug} câu {i}"
        if not q["type"]:
            errs.append(f"{tag}: thiếu nhãn loại [Hình ảnh]/[Thực hành]/[Cơ chế]")
        if not q["q"]:
            errs.append(f"{tag}: câu hỏi rỗng")
        if not q["a"]:
            errs.append(f"{tag}: thiếu '**Đáp án:**'")
        if q["type"] in ("practice", "mechanism"):
            has_reasoning = True
        if q["type"] == "image":
            has_image = True
            if not q["img"]:
                errs.append(f"{tag}: câu [Hình ảnh] phải có đường dẫn `images/...`")
            else:
                path = os.path.join(ROOT, slug, q["img"])
                if not os.path.exists(path):
                    errs.append(f"{tag}: ảnh không tồn tại: {q['img']}")
    if not has_reasoning:
        errs.append(f"{slug}: cần ít nhất 1 câu [Thực hành] hoặc [Cơ chế]")
    if not has_image:
        img_dir = os.path.join(ROOT, slug, "images")
        if os.path.isdir(img_dir) and any(
                f.lower().endswith((".jpg", ".jpeg", ".png", ".webp", ".gif"))
                for f in os.listdir(img_dir)):
            warns.append(f"{slug}: bài có ảnh nhưng không có câu [Hình ảnh]")
    return errs, warns, True


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("ids", nargs="*", help="chỉ kiểm các ID này (mặc định: toàn repo)")
    ap.add_argument("--strict", action="store_true",
                    help="bắt buộc MỌI bài được kiểm có mục Câu hỏi ôn tập")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args(argv)

    wanted = {x.strip() for x in a.ids if x.strip()}
    errs, warns, with_q, missing = [], [], 0, []
    for uid, slug in lessons():
        if wanted and uid not in wanted:
            continue
        e, w, ok = check_one(uid, slug, strict=a.strict)
        errs += e
        warns += w
        if ok:
            with_q += 1
        else:
            missing.append(slug)
    if wanted:
        found = {LESSON_RE.match(s).group(1) for _, s in lessons() if LESSON_RE.match(s)}
        for x in sorted(wanted - found):
            errs.append(f"không tìm thấy bài ID {x}")

    if errs:
        print("REVIEW-QUESTIONS FAIL:")
        for e in errs[:80]:
            print(" -", e)
        if len(errs) > 80:
            print(f" ... và {len(errs) - 80} lỗi nữa")
        return 1

    if not a.quiet:
        print(f"REVIEW-QUESTIONS PASS ({with_q} bài có mục ôn, "
              f"{len(missing)} bài chưa backfill, {len(warns)} cảnh báo)")
        for w in warns[:30]:
            print(" !", w)
        if len(warns) > 30:
            print(f" ! ... và {len(warns) - 30} cảnh báo nữa")
    return 0


if __name__ == "__main__":
    sys.exit(main())
