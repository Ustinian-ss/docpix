"""HTTP API 测试（FastAPI TestClient，走真实的上传 → 任务 → 下载链路）。"""

from __future__ import annotations

import io
import json
import time
import zipfile
from pathlib import Path

from app import config


def wait_done(client, job_id: str, timeout: float = 60.0) -> dict:
    deadline = time.time() + timeout
    record = {}
    while time.time() < deadline:
        r = client.get(f"/api/jobs/{job_id}")
        assert r.status_code == 200, r.text
        record = r.json()
        if record["status"] in ("done", "error", "canceled"):
            return record
        time.sleep(0.2)
    raise AssertionError(f"任务超时未结束：{record}")


def upload(path: Path, field: str = "files"):
    suffix = path.suffix.lower().lstrip(".")
    mime = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png",
            "pdf": "application/pdf"}.get(suffix, "application/octet-stream")
    return field, (path.name, path.read_bytes(), mime)


def test_index_and_static(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "docpix" in r.text
    js = client.get("/static/js/app.js")
    assert js.status_code == 200 and len(js.text) > 1000
    css = client.get("/static/css/style.css")
    assert css.status_code == 200 and len(css.text) > 1000


def test_system_info(client):
    r = client.get("/api/system")
    assert r.status_code == 200
    data = r.json()
    assert data["license"] == "MIT"
    assert "Ghostscript" in data["license_note"]
    keys = {e["key"] for e in data["engines"]}
    assert {"libreoffice", "pandoc", "qpdf", "tesseract"} <= keys
    assert data["limits"]["max_batch_files"] > 0


def test_system_formats(client):
    r = client.get("/api/system/formats")
    assert r.status_code == 200
    data = r.json()
    assert "pdf" in data["convert_matrix"]["md"]
    assert "png" in data["image_output"]
    assert "chi_sim" in data["ocr_languages"]
    assert "merge" in data["pdf_ops"]


def test_health(client):
    r = client.get("/api/system/health")
    assert r.status_code == 200 and r.json()["ok"] is True


def test_inspect_image(client, sample_jpg: Path):
    r = client.post("/api/inspect", files=[upload(sample_jpg, "file")])
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["kind"] == "image"
    assert data["image"]["width"] == 320


def test_inspect_pdf(client, sample_pdf: Path):
    r = client.post("/api/inspect", files=[upload(sample_pdf, "file")])
    assert r.status_code == 200
    assert r.json()["pdf"]["pages"] == 3


def test_inspect_empty_file_rejected(client):
    r = client.post("/api/inspect", files=[("file", ("empty.png", b"", "image/png"))])
    assert r.status_code == 400


def test_image_convert_job_end_to_end(client, sample_jpg: Path):
    r = client.post(
        "/api/jobs",
        data={"kind": "image", "op": "convert", "params": json.dumps({"format": "png", "quality": 70})},
        files=[upload(sample_jpg)],
    )
    assert r.status_code == 202, r.text
    job = r.json()
    assert job["status"] in ("pending", "running")

    done = wait_done(client, job["id"])
    assert done["status"] == "done", done
    assert done["progress"] == 1.0
    assert len(done["outputs"]) == 1
    out = done["outputs"][0]
    assert out["name"].endswith(".png") and out["kind"] == "image"

    dl = client.get(out["url"])
    assert dl.status_code == 200 and dl.content[:8] == b"\x89PNG\r\n\x1a\n"

    pv = client.get(out["preview_url"])
    assert pv.status_code == 200 and pv.headers["content-type"].startswith("image/")

    assert client.delete(f"/api/jobs/{job['id']}").status_code == 200
    assert client.get(f"/api/jobs/{job['id']}").status_code == 404


def test_outputs_zip_bundles_every_output(client, sample_jpg: Path, sample_png: Path):
    """多产物任务能一次打包下载；zip 不能被算成产物，也不该留在磁盘上。"""
    r = client.post(
        "/api/jobs",
        data={"kind": "image", "op": "convert", "params": json.dumps({"format": "png"})},
        files=[upload(sample_jpg), upload(sample_png)],
    )
    assert r.status_code == 202, r.text
    job = wait_done(client, r.json()["id"])
    assert job["status"] == "done", job
    names = sorted(o["name"] for o in job["outputs"])
    assert len(names) == 2

    zr = client.get(f"/api/jobs/{job['id']}/zip")
    assert zr.status_code == 200, zr.text
    assert zr.headers["content-type"] == "application/zip"
    assert "attachment" in zr.headers["content-disposition"]

    with zipfile.ZipFile(io.BytesIO(zr.content)) as zf:
        assert sorted(zf.namelist()) == names
        # 每个成员都得是完整的 PNG，不是空壳
        for name in names:
            assert zf.read(name)[:8] == b"\x89PNG\r\n\x1a\n"

    # zip 写在 .tmp 而不是 out/：产物列表不能被自己污染
    again = client.get(f"/api/jobs/{job['id']}").json()
    assert sorted(o["name"] for o in again["outputs"]) == names

    # 响应发完后临时 zip 应被清理
    assert not (config.TMP_DIR / "zips" / f"{job['id']}.zip").exists()

    assert client.get("/api/jobs/does-not-exist/zip").status_code == 404
    client.delete(f"/api/jobs/{job['id']}")


def test_pdf_merge_job_and_preview(client, sample_pdf: Path):
    r = client.post(
        "/api/jobs",
        data={"kind": "pdf", "op": "merge", "params": "{}"},
        files=[upload(sample_pdf), upload(sample_pdf)],
    )
    assert r.status_code == 202, r.text
    done = wait_done(client, r.json()["id"])
    assert done["status"] == "done", done
    out = done["outputs"][0]
    assert out["kind"] == "pdf"
    dl = client.get(out["url"])
    assert dl.status_code == 200 and dl.content[:5] == b"%PDF-"
    pv = client.get(out["preview_url"])
    assert pv.status_code == 200 and pv.content[:8] == b"\x89PNG\r\n\x1a\n"
    client.delete(f"/api/jobs/{done['id']}")


def test_pdf_extract_text_job(client, sample_pdf: Path):
    r = client.post("/api/jobs", data={"kind": "pdf", "op": "extract_text", "params": "{}"},
                    files=[upload(sample_pdf)])
    done = wait_done(client, r.json()["id"])
    assert done["status"] == "done", done
    out = done["outputs"][0]
    assert out["kind"] == "text"
    text = client.get(out["url"]).text
    assert "docpix" in text.lower()


def test_job_validation_errors(client, sample_jpg: Path):
    # 未知 kind
    assert client.post("/api/jobs", data={"kind": "nope", "op": "convert"},
                       files=[upload(sample_jpg)]).status_code == 400
    # kind 与 op 不匹配
    assert client.post("/api/jobs", data={"kind": "pdf", "op": "resize"},
                       files=[upload(sample_jpg)]).status_code == 400
    # convert 缺少 target
    assert client.post("/api/jobs", data={"kind": "convert", "op": "convert", "params": "{}"},
                       files=[upload(sample_jpg)]).status_code == 422
    # params 不是合法 JSON
    assert client.post("/api/jobs", data={"kind": "image", "op": "convert", "params": "{"},
                       files=[upload(sample_jpg)]).status_code == 400
    # quality 越界
    r = client.post("/api/jobs",
                    data={"kind": "image", "op": "convert", "params": json.dumps({"format": "png", "quality": 999})},
                    files=[upload(sample_jpg)])
    assert r.status_code == 422
    # 没有文件
    assert client.post("/api/jobs", data={"kind": "image", "op": "convert"}).status_code == 422


def test_job_not_found_and_list(client):
    assert client.get("/api/jobs/does-not-exist").status_code == 404
    assert client.post("/api/jobs/does-not-exist/cancel").status_code == 404
    assert client.delete("/api/jobs/does-not-exist").status_code == 404
    r = client.get("/api/jobs?limit=5")
    assert r.status_code == 200 and isinstance(r.json(), list)


def test_password_is_masked_in_record(client, sample_pdf: Path):
    r = client.post("/api/jobs",
                    data={"kind": "pdf", "op": "encrypt",
                          "params": json.dumps({"user_password": "topsecret", "allow_print": True})},
                    files=[upload(sample_pdf)])
    assert r.status_code == 202, r.text
    job = r.json()
    assert job["params"]["user_password"] == "***"
    done = wait_done(client, job["id"])
    assert done["status"] == "done", done
    client.delete(f"/api/jobs/{job['id']}")

def make_form_pdf(path: Path) -> Path:
    """造一个带 AcroForm 的 PDF 供表单填写用例使用。"""
    from reportlab.pdfgen import canvas

    c = canvas.Canvas(str(path), pagesize=(400, 300))
    c.setFont("Helvetica", 12)
    c.drawString(50, 260, "docpix form")
    c.acroForm.textfield(name="fullname", x=50, y=200, width=220, height=24,
                         fontSize=12, forceBorder=True)
    c.acroForm.textfield(name="email", x=50, y=150, width=220, height=24,
                         fontSize=12, forceBorder=True)
    c.showPage()
    c.save()
    return path


def test_inspect_reports_form_fields(client, workdir: Path):
    src = make_form_pdf(workdir / "form.pdf")
    r = client.post("/api/inspect", files=[upload(src, field="file")])
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["kind"] == "pdf"
    names = [f["name"] for f in data["pdf"]["form_fields"]]
    assert names == ["fullname", "email"], names


def test_pdf_fill_form_job(client, workdir: Path):
    from pypdf import PdfReader

    src = make_form_pdf(workdir / "form.pdf")
    params = json.dumps({"form_values": {"fullname": "Zhang San",
                                         "email": "a@b.c"}})
    r = client.post("/api/jobs", data={"kind": "pdf", "op": "fill_form", "params": params},
                    files=[upload(src)])
    assert r.status_code == 202, r.text
    done = wait_done(client, r.json()["id"])
    assert done["status"] == "done", done

    out = done["outputs"][0]
    assert out["name"].endswith("_filled.pdf"), out["name"]
    dl = client.get(out["url"])
    assert dl.status_code == 200 and dl.content[:5] == b"%PDF-"

    written = workdir / "downloaded.pdf"
    written.write_bytes(dl.content)
    values = {f["name"]: f["value"] for f in
              __import__("app.engines.pdfops", fromlist=["pdfops"]).list_fields(written)}
    assert values["fullname"] == "Zhang San"
    assert values["email"] == "a@b.c"
    assert len(PdfReader(str(written)).pages) == 1
    client.delete(f"/api/jobs/{done['id']}")


def test_pdf_fill_form_without_fields_is_rejected(client, workdir: Path):
    src = make_form_pdf(workdir / "form.pdf")
    r = client.post("/api/jobs", data={"kind": "pdf", "op": "fill_form", "params": "{}"},
                    files=[upload(src)])
    done = wait_done(client, r.json()["id"])
    assert done["status"] == "error"
    assert "字段" in (done.get("error") or "")


def test_pdf_add_note_job(client, sample_pdf: Path):
    from pypdf import PdfReader

    params = json.dumps({"text": "这段需要复核", "page": 2})
    r = client.post("/api/jobs", data={"kind": "pdf", "op": "add_note", "params": params},
                    files=[upload(sample_pdf)])
    assert r.status_code == 202, r.text
    done = wait_done(client, r.json()["id"])
    assert done["status"] == "done", done

    out = done["outputs"][0]
    assert out["name"].endswith("_noted.pdf"), out["name"]
    dl = client.get(out["url"])
    assert dl.status_code == 200 and dl.content[:5] == b"%PDF-"

    tmp = Path(config.TMP_DIR) / "note_check.pdf"
    tmp.parent.mkdir(parents=True, exist_ok=True)
    tmp.write_bytes(dl.content)
    try:
        annots = PdfReader(str(tmp)).pages[1].get("/Annots")
        assert annots, "第 2 页应该有批注"
    finally:
        tmp.unlink(missing_ok=True)
    client.delete(f"/api/jobs/{done['id']}")
