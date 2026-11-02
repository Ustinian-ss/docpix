"""保证 ``tools/*.ps1`` 以 UTF-8 **with BOM** 保存。

为什么要专门写测试
------------------
PowerShell 5.1（Windows 10/11 自带的那个）在读取**没有 BOM** 的 ``.ps1`` 时会按
系统 ANSI 代码页（简体中文机器上是 GBK）解析。文件本身是 UTF-8，于是中文注释和
字符串全部变成乱码，接着抛出的是这种毫无提示性的错误：

    Unexpected token 'docpix-v$Version-win64.zip" in expression or statement.
    The string is missing the terminator: ".

本项目已经因此踩过两次（一次是新建脚本，一次是编辑器保存时把 BOM 去掉了）。
手工检查很容易忘，所以直接进 CI：这两个用例就是那道闸门。
"""

from __future__ import annotations

from pathlib import Path

import pytest

TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
PS1_FILES = sorted(TOOLS_DIR.glob("*.ps1"))

UTF8_BOM = b"\xef\xbb\xbf"


def test_tools_dir_has_scripts() -> None:
    """目录结构没被挪动过——不然下面两个参数化用例会「零用例通过」而失去意义。"""
    assert PS1_FILES, f"{TOOLS_DIR} 下没找到任何 .ps1，测试本身失效了"


@pytest.mark.parametrize("path", PS1_FILES, ids=[p.name for p in PS1_FILES])
def test_ps1_starts_with_utf8_bom(path: Path) -> None:
    head = path.read_bytes()[:3]
    assert head == UTF8_BOM, (
        f"{path.name} 缺少 UTF-8 BOM；PowerShell 5.1 会按 ANSI 解析导致中文乱码"
        f"（重新保存为『UTF-8 with BOM』即可）"
    )


@pytest.mark.parametrize("path", PS1_FILES, ids=[p.name for p in PS1_FILES])
def test_ps1_decodes_as_utf8(path: Path) -> None:
    """BOM 之外还要求真的是合法 UTF-8，避免文件被写坏成别的编码。"""
    text = path.read_text(encoding="utf-8-sig")
    assert text.strip(), f"{path.name} 是空文件"
