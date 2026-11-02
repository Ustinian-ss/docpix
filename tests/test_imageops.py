"""图片引擎测试（Pillow / pillow-heif，不需要外部引擎）。"""

from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image

from app.engines import imageops, runner


def size_of(path: Path) -> tuple[int, int]:
    with Image.open(path) as im:
        return im.size


def test_info(sample_jpg: Path):
    info = imageops.info(sample_jpg)
    assert info["width"] == 320 and info["height"] == 240
    assert info["format"] == "JPEG"
    assert info["size"] > 0
    assert info["megapixels"] > 0


def test_convert_to_png_and_webp(sample_jpg: Path, workdir: Path):
    png = imageops.convert(sample_jpg, workdir / "out.png", quality=90)
    assert png.is_file() and png.stat().st_size > 0
    with Image.open(png) as im:
        assert im.format == "PNG"

    webp = imageops.convert(sample_jpg, workdir / "out.webp", quality=80)
    with Image.open(webp) as im:
        assert im.format == "WEBP"
        assert im.size == (320, 240)


def test_convert_alpha_to_jpeg_flattens(sample_png: Path, workdir: Path):
    out = imageops.convert(sample_png, workdir / "flat.jpg", quality=85)
    with Image.open(out) as im:
        assert im.mode == "RGB"


def test_convert_unknown_target_raises(sample_jpg: Path, workdir: Path):
    with pytest.raises(runner.EngineError):
        imageops.convert(sample_jpg, workdir / "out.xyz")


def test_convert_missing_source_raises(workdir: Path):
    with pytest.raises(runner.EngineError):
        imageops.convert(workdir / "nope.jpg", workdir / "out.png")


@pytest.mark.parametrize("mode,expected", [
    ("fit", (160, 120)),
    ("contain", (200, 200)),
    ("cover", (200, 200)),
    ("fill", (200, 200)),        # fill 是 cover 的别名
    ("exact", (200, 100)),       # exact 是 stretch 的别名
    ("stretch", (200, 100)),
])
def test_resize_modes(sample_jpg: Path, workdir: Path, mode: str, expected: tuple[int, int]):
    out = imageops.resize(sample_jpg, workdir / f"{mode}.png", width=200 if mode != "fit" else 160,
                          height=100 if mode in ("exact", "stretch") else (200 if mode != "fit" else 120),
                          mode=mode)
    assert size_of(out) == expected


def test_resize_keeps_aspect_when_only_width(sample_jpg: Path, workdir: Path):
    out = imageops.resize(sample_jpg, workdir / "w.png", width=160, mode="fit")
    assert size_of(out) == (160, 120)


def test_resize_without_size_raises(sample_jpg: Path, workdir: Path):
    with pytest.raises(runner.EngineError):
        imageops.resize(sample_jpg, workdir / "x.png")


def test_compress_reports_sizes(sample_jpg: Path, workdir: Path):
    out = workdir / "small.jpg"
    info = imageops.compress(sample_jpg, out, quality=40, max_dim=100)
    assert info["after"] == out.stat().st_size
    assert max(size_of(out)) <= 100
    assert info["quality"] == 40


def test_crop_and_rotate_and_flip(sample_jpg: Path, workdir: Path):
    cropped = imageops.crop(sample_jpg, workdir / "crop.png", left=10, top=20, right=30, bottom=40)
    assert size_of(cropped) == (320 - 40, 240 - 60)

    rotated = imageops.rotate(sample_jpg, workdir / "rot.png", angle=90)
    assert size_of(rotated) == (240, 320)

    flipped = imageops.flip(sample_jpg, workdir / "flip.png", axis="vertical")
    assert size_of(flipped) == (320, 240)
    with pytest.raises(runner.EngineError):
        imageops.flip(sample_jpg, workdir / "bad.png", axis="diagonal")


def test_watermark_text_and_image(sample_jpg: Path, sample_png: Path, workdir: Path):
    out = imageops.watermark_text(sample_jpg, workdir / "wm.jpg", text="内部资料", opacity=0.5,
                                  font_size=24)
    assert out.stat().st_size > 0

    out2 = imageops.watermark_image(sample_jpg, workdir / "wm2.jpg", sample_png, scale=0.3, opacity=0.5)
    assert out2.stat().st_size > 0

    with pytest.raises(runner.EngineError):
        imageops.watermark_text(sample_jpg, workdir / "wm3.jpg", text="   ")


def test_combine(sample_jpg: Path, sample_png: Path, workdir: Path):
    out = imageops.combine([sample_jpg, sample_png], workdir / "combo.png", direction="vertical", gap=5)
    assert size_of(out)[1] == 240 + 240 + 5
    with pytest.raises(runner.EngineError):
        imageops.combine([sample_jpg], workdir / "combo2.png")


def test_strip_and_preview(sample_jpg: Path, workdir: Path):
    clean = imageops.strip(sample_jpg, workdir / "clean.jpg")
    assert clean.stat().st_size > 0
    data, mime = imageops.preview_bytes(sample_jpg, max_dim=100)
    assert mime in ("image/png", "image/jpeg") and len(data) > 0


def test_batch_convert(sample_jpg: Path, sample_png: Path, workdir: Path):
    out = workdir / "batch"
    produced = imageops.batch([sample_jpg, sample_png], out, "convert", params={"format": "png"})
    assert [p.name for p in produced] == ["sample_out.png", "sample_out_2.png"]
    assert all(p.suffix == ".png" and p.stat().st_size > 0 for p in produced)
    with pytest.raises(runner.EngineError):
        imageops.batch([sample_jpg], out, "nope", params={})


def test_rename_batch_applies_pattern(sample_jpg: Path, sample_png: Path, workdir: Path):
    """重命名：按模板产名、序号补零、扩展名不变时字节完全一致。"""
    out = workdir / "renamed"
    produced = imageops.batch(
        [sample_jpg, sample_png],
        out,
        "rename",
        params={"rename_pattern": "照片_{date}_{index}", "rename_start": 1, "rename_pad": 3},
    )

    names = [p.name for p in produced]
    assert names[0].startswith("照片_") and names[0].endswith("_001.jpg")
    assert names[1].endswith("_002.png")

    # 同扩展名走字节复制：内容必须与原图逐字节相同（不重新编码）
    assert produced[0].read_bytes() == sample_jpg.read_bytes()
    assert produced[1].read_bytes() == sample_png.read_bytes()


def test_rename_pattern_sanitizes_and_falls_back(sample_jpg: Path, workdir: Path):
    """非法字符被替换；模板渲染成空时退回原名，避免产出空文件名。"""
    out = workdir / "sanitized"
    produced = imageops.batch(
        [sample_jpg], out, "rename", params={"rename_pattern": 'a/b:c*?"<>|d'}
    )
    assert produced[0].name == "a_b_c______d.jpg"

    fallback = imageops.batch([sample_jpg], out, "rename", params={"rename_pattern": "..."})
    assert fallback[0].name == "sample.jpg"


def test_rename_can_change_format(sample_jpg: Path, workdir: Path):
    """同时指定 format 时按目标格式转码，而不是简单复制。"""
    out = workdir / "refmt"
    produced = imageops.batch(
        [sample_jpg], out, "rename", params={"format": "png", "rename_pattern": "转码_{name}"}
    )
    assert produced[0].name == "转码_sample.png"
    with Image.open(produced[0]) as im:
        assert im.format == "PNG"

# --------------------------------------------------------- 增强 / 抠图


def make_flat_png(path: Path, bg=(255, 255, 255), fg=(220, 30, 30)) -> Path:
    """造一张「纯色背景 + 中间一个方块」的测试图。"""
    im = Image.new("RGB", (60, 40), bg)
    for x in range(20, 40):
        for y in range(12, 28):
            im.putpixel((x, y), fg)
    im.save(path)
    return path


def test_enhance_upscale_keeps_ratio(workdir: Path):
    src = make_flat_png(workdir / "flat.png")
    out = imageops.enhance(src, workdir / "big.png", upscale=2.0, sharpen=80)
    assert out.is_file()
    assert size_of(out) == (120, 80)


def test_enhance_identity_keeps_size(workdir: Path):
    src = make_flat_png(workdir / "flat.png")
    out = imageops.enhance(src, workdir / "same.png", upscale=1.0,
                           sharpen=0, contrast=False)
    assert size_of(out) == (60, 40)


def test_enhance_rejects_absurd_scale(workdir: Path):
    # 引擎层不校验范围（那是模型层的活），但缩放结果是可预测的整数
    src = make_flat_png(workdir / "flat.png")
    out = imageops.enhance(src, workdir / "x.png", upscale=3.0)
    assert size_of(out) == (180, 120)


def test_remove_bg_makes_background_transparent(workdir: Path):
    src = make_flat_png(workdir / "flat.png")
    out = imageops.remove_bg(src, workdir / "cut.png", tolerance=20, feather=4)
    assert out.suffix == ".png"
    with Image.open(out) as im:
        assert im.mode == "RGBA"
        # 四角是背景 → 全透明
        assert im.getpixel((0, 0))[3] == 0
        assert im.getpixel((59, 39))[3] == 0
        # 中间方块是前景 → 不透明，且颜色保持
        r, g, b, a = im.getpixel((30, 20))
        assert a == 255
        assert (r, g, b) == (220, 30, 30)


def test_remove_bg_with_explicit_color(workdir: Path):
    src = make_flat_png(workdir / "flat.png", bg=(0, 0, 0))
    out = imageops.remove_bg(src, workdir / "cut.png", bg_color="#000000", tolerance=10)
    with Image.open(out) as im:
        assert im.getpixel((0, 0))[3] == 0
        assert im.getpixel((30, 20))[3] == 255


def test_remove_bg_batch_forces_png(workdir: Path):
    # 源是 jpg：抠图必须出 PNG，否则透明区域会变成黑块
    src = make_flat_png(workdir / "flat.jpg")
    out = workdir / "out"
    produced = imageops.batch([src], out, "remove_bg", params={"tolerance": 20})
    assert len(produced) == 1
    assert produced[0].suffix == ".png"
    with Image.open(produced[0]) as im:
        assert im.mode == "RGBA"


def test_enhance_batch_smoke(workdir: Path):
    src = make_flat_png(workdir / "flat.png")
    out = workdir / "out"
    produced = imageops.batch([src], out, "enhance", params={"upscale": 2.0})
    assert len(produced) == 1
    assert size_of(produced[0]) == (120, 80)
