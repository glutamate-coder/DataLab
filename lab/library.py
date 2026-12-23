"""Page-addressable local document retrieval. Store locators, never raw documents in runs."""

from __future__ import annotations

import base64
import re
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from posixpath import basename, dirname, join, normpath
from zipfile import ZipFile

from defusedxml import ElementTree as ET


def relations(z, part):
    path = join(dirname(part), "_rels", basename(part) + ".rels")
    if path not in z.namelist():
        return {}
    links = {}
    for rel in ET.fromstring(z.read(path)):
        if rel.get("TargetMode") == "External":
            continue
        target = normpath(join(dirname(part), rel.get("Target", ""))).lstrip("/")
        if target in z.NameToInfo:
            links[rel.get("Id")] = target
    return links


def slides(path):
    with ZipFile(path) as z:
        main = "ppt/presentation.xml"
        if main in z.namelist():
            links = relations(z, main)
            ids = ET.fromstring(z.read(main)).findall(".//{*}sldIdLst/{*}sldId")
            parts = [
                links[next(v for k, v in x.attrib.items() if k.endswith("}id"))]
                for x in ids
            ]
        else:
            parts = sorted(
                (
                    k
                    for k in z.namelist()
                    if re.fullmatch(r"ppt/slides/slide\d+.xml", k)
                ),
                key=lambda k: int(re.search(r"(\d+)\.xml", k)[1]),
            )
        if not parts:
            raise ValueError("PPTX 未找到可读取的幻灯片")
        for i, part in enumerate(parts, 1):
            root = ET.fromstring(z.read(part))
            links = relations(z, part)
            text = [
                "".join(t.text or "" for t in para.findall(".//{*}t"))
                for para in root.findall(".//{*}p")
            ]
            if not any(text):
                text = [t.text or "" for t in root.findall(".//{*}t")]
            images = [
                links[v]
                for img in root.findall(".//{*}blip")
                for k, v in img.attrib.items()
                if k.endswith("}embed") and v in links
            ]
            for chart in root.findall(".//{*}chart"):
                target = next(
                    (links[v] for v in chart.attrib.values() if v in links), None
                )
                if target:
                    info = ET.fromstring(z.read(target))
                    text.append(
                        "图表标签与缓存值（需核实对应关系） "
                        + " ".join(
                            t.text or ""
                            for t in info.iter()
                            if t.tag.endswith(("}v", "}t"))
                        )
                    )
            yield f"第 {i} 页", "\n".join(text), images


def sections(path):
    ext = path.suffix.lower()
    if ext == ".pptx":
        yield from slides(path)
    elif ext == ".docx":
        from docx import Document
        from docx.table import Table
        from docx.text.paragraph import Paragraph

        document = Document(path)
        chapter = ""
        paragraph = table = 0
        for item in document.iter_inner_content():
            if isinstance(item, Paragraph):
                paragraph += 1
                if item.style and item.style.name.startswith("Heading"):
                    chapter = item.text[:100]
                loc = f"第 {paragraph} 段"
                body = item.text
            elif isinstance(item, Table):
                table += 1
                loc = f"表 {table}"
                body = "\n".join(
                    "\t".join(c.text for c in row.cells) for row in item.rows
                )
            else:
                continue
            images = [
                document.part.related_parts[v].partname.lstrip("/")
                for el in item._element.xpath(".//a:blip")
                for k, v in el.attrib.items()
                if k.endswith("}embed") and v in document.part.related_parts
            ]
            yield " · ".join(filter(None, [chapter, loc])), body, images
    elif ext == ".pdf":
        from pypdf import PdfReader

        pdf = PdfReader(path)
        for i, page in enumerate(pdf.pages, 1):
            body = page.extract_text() or ""
            resources = page.get("/Resources")
            has_images = resources and resources.get_object().get("/XObject")
            yield f"第 {i} 页", body, [i] if has_images else []
    else:
        from .dataio import decoded

        text = decoded(path).splitlines()
        for i in range(0, len(text), 25):
            yield (
                f"第 {i + 1}–{min(len(text), i + 25)} 行",
                "\n".join(text[i : i + 25]),
                [],
            )


def image_url(path, ref):
    from PIL import Image

    if path.suffix.lower() == ".pdf":
        from pypdf import PdfReader

        image = PdfReader(path).pages[ref - 1].images[0].image
    else:
        with ZipFile(path) as z:
            if z.getinfo(ref).file_size > 32 * 1024 * 1024:
                raise ValueError("内嵌图片过大")
            image = Image.open(BytesIO(z.read(ref)))
    if image.width * image.height > 32000000:
        raise ValueError("图片过大")
    image.thumbnail((1440, 1440))
    out = BytesIO()
    image.convert("RGB").save(out, "JPEG", quality=88)
    return "data:image/jpeg;base64," + base64.b64encode(out.getvalue()).decode("ascii")


def terms(text):
    words = set(re.findall(r"[a-z0-9_]{2,}", text.lower()))
    for run in re.findall(r"[\u3400-\u9fff]+", text):
        words.update(run[i : i + 2] for i in range(max(1, len(run) - 1)))
    return words


@lru_cache(maxsize=24)
def index(path, version):
    result = []
    for location, body, images in sections(path):
        body = body.strip()
        if not body and not images:
            continue
        for i in range(0, max(len(body), 1), 1100):
            title = (
                location if len(body) <= 1200 else f"{location} · 片段 {i // 1100 + 1}"
            )
            text = body[i : i + 1200]
            result.append(
                (title, text, images if i == 0 else [], terms(title + " " + text))
            )
            if i + 1200 >= len(body):
                break
    if not result:
        raise ValueError("无可查阅内容")
    return result


def _input_keys(project, inputs):
    """Selected inputs and byte-identical library copies follow row permissions."""
    from .dataio import sha

    paths = {Path(item["path"]) for item in inputs}
    versions = set()
    sizes = {f["size"] for f in project.files if f["kind"] == "文本"}
    for item in inputs:
        if version := item.get("sha"):
            versions.add(version)
        elif sizes:
            path = project.file(item["path"])
            if path.stat().st_size in sizes:
                versions.add(sha(path))
    return paths, versions


def lookup(project, query, images=False, *, inputs=(), catalog=None, filename=""):
    from .dataio import sha

    # File extensions in a request are not keywords for other documents' contents.
    words = terms(
        re.sub(r"\.(?:docx|pptx|pdf|txt|md)(?![a-z0-9])", "", query, flags=re.I)
    )
    pages = set(re.findall(r"第?\s*(\d+)\s*页", query))
    pages.update(re.findall(r"\b(?:page|slide|p\.)\s*#?\s*(\d+)\b", query, re.I))
    want_picture = bool(
        re.search(
            r"截图|图示|示意图|图表|图片|流程图|图中|图例|读图|扫描|image|chart|scan|figure",
            query,
            re.I,
        )
    )
    ranked = []
    errors = []
    excluded, versions = _input_keys(project, inputs)
    for f in project.files:
        if f["kind"] != "文本" or Path(f["path"]) in excluded:
            continue
        name = f["path"]
        label = Path(name).name
        if filename and filename.casefold() != label.casefold():
            continue
        try:
            path = project.file(name)
            version = sha(path)
            if version in versions:
                continue
            if catalog is not None and len(catalog) < 80 and label not in catalog:
                catalog.append(label)
            chunks = index(path, version)
            filename_terms = terms(Path(name).stem)
            scores = []
            for i, (location, body, pics, tokens) in enumerate(chunks):
                page_match = any(f"第 {n} 页" in location for n in pages)
                score = len(words & (tokens | filename_terms)) + (
                    100 if page_match else 0
                )
                if label.casefold() in query.casefold():
                    score += 10
                if pics and want_picture:
                    score += 2
                if not query:
                    score += int(i == 0)
                scores.append(score)
            for i, (location, body, pics, tokens) in enumerate(chunks):
                score = scores[i]
                if not score and query and max(scores[max(0, i - 1) : i + 2]) > 0:
                    score = 0.5
                ranked.append((score, name, version, i, location, body, pics))
        except Exception:
            errors.append(
                {
                    "name": name,
                    "location": "无法读取",
                    "text": "文件不可用、加密或格式受损，请手动核对。",
                }
            )
    ranked.sort(key=lambda x: -x[0])
    if query:
        ranked = [entry for entry in ranked if entry[0] > 0]
    elif len(ranked) > 10:
        ranked = [ranked[i * (len(ranked) - 1) // 9] for i in range(10)]
    selected = []
    used = 0
    for score, name, version, i, location, body, pics in ranked[:10]:
        item = dict(name=name, version=version, part=i, location=location, text=body)
        if pics:
            item["image_status"] = "含图，未读取图像，请核对原页"
            direct_page = any(f"第 {n} 页" in location for n in pages)
            if (
                images
                and score >= 1
                and (direct_page if pages else want_picture or query and not body)
            ):
                for ref in pics:
                    if used >= 2:
                        break
                    try:
                        url = image_url(project.file(name), ref)
                        item.setdefault("_pictures", []).append(url)
                        used += 1
                        item["image_status"] = "仅查阅所附内嵌图片，未渲染整页"
                    except Exception:
                        item["image_status"] = "有图片未能解析，需手动核对"
        selected.append(item)
    return selected + errors


def pinned_text(project, sources, *, inputs=()):
    """Only include the exact versions selected while designing the approved plan."""
    from .dataio import sha

    versions = {}
    docs = []
    excluded, input_versions = _input_keys(project, inputs)
    for source in sources:
        name = source["name"]
        if Path(name) in excluded or source.get("version") in input_versions:
            continue
        path = project.file(name)
        if name not in versions:
            versions[name] = sha(path)
        if versions[name] != source["version"]:
            raise ValueError(f"方案依据 {name} 已更新，请核对资料并重新确认方案。")
        location, body, _, _ = index(path, versions[name])[source["part"]]
        docs.append({**source, "location": location, "text": body})
    return docs


def reference(project, source):
    from .dataio import sha

    if not any(
        f["kind"] == "文本" and f["path"] == source["name"] for f in project.files
    ):
        raise ValueError("资料已移除或不属于项目文本。")
    path = project.file(source["name"])
    version = sha(path)
    if version != source["version"]:
        raise ValueError("资料版本已改变，旧引用不能指向新内容。请重新查阅。")
    title, text, pics, _ = index(path, version)[int(source["part"])]
    data = dict(name=source["name"], location=title, text=text)
    if pics:
        try:
            data["image"] = image_url(path, pics[0])
        except Exception:
            data["warning"] = "无法预览内嵌图片，请查看原文件。"
    return data
