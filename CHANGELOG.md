# 更新日志

本项目的版本号遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

## v1.1.0（2026-11-02）

### 新增

* **产物打包下载**：新接口 `GET /api/jobs/{id}/zip`，把一次任务的全部产物打成一个
  zip 一次下完；界面上产物多于一个时会出现「打包下载 (N)」按钮。
  * 已经是压缩格式的产物（jpg/png/pdf/docx…）用 `ZIP_STORED`，省 CPU 又不掉体积；
  * zip 落在 `.tmp/zips/` 而不是 `out/`，否则它自己会被当成产物列出来；
  * 先写 `.part` 再原子替换，并发点两次也不会读到半个 zip；响应发完自动删除。
* **图片批量重命名**（第 12 个图片操作）：按模板生成新文件名，占位符
  `{name}` / `{index}` / `{n}` / `{ext}` / `{date}`，支持序号起点与补零位数。
  * 扩展名不变时走**字节级复制**，不重新编码 —— 无损且几乎不耗 CPU；
  * 模板里的 Windows 非法字符会被替换成 `_`，渲染成空则退回原名；
  * 同时给 `format` 时会先转码再按模板命名。
* **依赖锁定** `requirements.lock`：冻结 60 个包的确切版本，由
  `tools/lock_requirements.ps1` 生成；`tools/build_exe.ps1` 打包时会比对当前环境与
  锁文件，不一致就打黄色告警，避免「发出去的 exe 和验证过的不是同一套依赖」。
* **持续集成**：`.github/workflows/ci.yml` —— `ruff` 校验（版本从锁文件读）、
  Windows + Python 3.13 的 `pytest -m "not engines"` 为阻断项，
  Linux 上的同一套测试作为参考项（不阻断）。

### 修复

* **任务层丢弃图片参数**：`_IMAGE_PARAM_KEYS` 白名单漏掉了 `margin_mm`、
  `size`、以及新增的重命名参数，导致 `to_ico` 的 `size` 永远取默认 256、
  `watermark_image` 的边距永远取 5mm —— 前端改了也没用，且不报错。
  已补齐白名单，并给 `TaskParams` 补上 `size` 字段。
* **PDF 压缩扫不到嵌在表单里的位图**：`_downsample_images` 用的是 `pikepdf.Page.images`，
  该属性在 pikepdf 10.x 已弃用，且不会递归进 form XObject。改用
  `page.get_images()`（默认递归），压缩率更稳定，也避免了下个主版本直接报错。
* **页码 / 文字水印 / 图片水印触发的 pypdf 弃用告警**：原来是先 `PdfWriter()`、
  再对 `reader.pages` 里的页调 `merge_page()`，pypdf 已标记这种「未挂到 writer 的页
  调 `replace_contents`」的用法不可靠（7.0 移除）。三处统一改成
  `PdfWriter(clone_from=reader)`，在 writer 自己的页对象上叠加。
* `crop()` 里 `l/t/r/b` 单字母变量改为 `x0/y0/x1/y1`（ruff E741）。
* `system_info()` 删掉一处赋值后从未使用的 `registry.missing_required()`。

### 质量

* ruff 全绿（`E/F/W/I/UP/B/C4` 共 20 项告警清零）。
* `runner.run()` 改用 `capture_output=True`。
* 重新验证发布链路：`pytest` 101 项、HTTP 冒烟 31 项、界面无头 Edge 66 项，
  以及 **打包产物** 的 31 项冒烟（HEIC/libheif、pdfium 渲染、`ocrmypdf` 子进程重入、
  多产物打包下载）全部通过；CI 用的那条命令（`pytest -m "not engines"`）本地 91 项通过。
* 新增 `tests/test_tools_encoding.py`：强制 `tools/*.ps1` 带 UTF-8 BOM，
  把「PowerShell 5.1 按 ANSI 解析中文脚本」这个已经踩过两次的坑固化成测试。

## v1.0.0（2026-10-03）

首个正式版本。定位：**本地优先**的文档 / 图片转换服务 —— 默认只监听
`127.0.0.1`，文件不出本机，引擎全部以独立进程调用。

### 功能

* **图片（11 个操作）**：格式转换（JPG/PNG/WebP/AVIF/HEIC/BMP/GIF/TIFF/ICO）、
  缩放（fit/contain/cover/stretch）、压缩、裁剪、旋转、翻转、文字水印、图片水印、
  清除 EXIF/GPS/ICC、多图拼接、生成 `.ico` 图标。
* **PDF（18 个操作）**：合并、拆分（每页/范围/对半/每 N 页）、取页、删页、重排、
  旋转、压缩、加密、解密、页码、文字水印、图片水印、转图片、图片转 PDF、
  抽取文本、改元数据、线性化、修复。
* **文档转换（链路规划器）**：任意「源格式 → 目标格式」自动拼接步骤。
  Markdown → PDF 走 `pandoc(md→html)` → `LibreOffice(html→pdf)`，
  因为 Pandoc 本身不能直接产 PDF。
* **OCR**：扫描件 PDF / 图片 → 可搜索 PDF（`ocrmypdf` + Tesseract），
  输出类型 `pdf / pdfa / pdfa-1 / pdfa-2 / pdfa-3 / txt`，语言列表按实际安装的
  tessdata 展示（中英日韩等 10 种）。
* **任务系统**：异步执行（并发 4）、进度轮询、取消、删除、产物下载与在线预览
  （PDF 首页渲染成 PNG）。
* **中文界面**：原生 ES module，无框架、无 CDN、无构建步骤，6 个标签页。
* **引擎按需下载**：`tools/fetch_engines.ps1`（LibreOffice / Pandoc / qpdf，幂等、
  `curl -C -` 断点续传）、`tools/fetch_tesseract.ps1`（Tesseract + `chi_sim`）。

### 发布物

* Windows exe（PyInstaller onedir）：`docpix.exe` 16.9 MB，解包后 150.7 MB，
  免 Python 环境，双击即用。外部引擎不随包分发，首次运行时按需下载到 exe 旁的
  `bin/`。打包脚本：`tools/build_exe.ps1`。

### 修复（开发期间发现并解决）

* **Windows 上任务永远停在 `running / 0%`**：任务记录用「临时文件 + `os.replace`」
  原子写入，而前端一直在轮询读它；Windows 的 `os.replace` 遇到目标文件被其它线程
  打开会抛 `PermissionError [WinError 5]`，而写入失败被静默吞掉 —— 产物已经生成，
  界面却永远显示进行中。压测复现：18552 次写入失败 13597 次（73%）。
  修法：替换带退避重试、临时文件名带 `pid-线程号`、失败至少记一条 warning。
  回归用例见 `tests/test_storage.py`。
* **`to_ico` 的产物扩展名跟着源文件走**，导致 ICO 字节被写进 `xxx_out.png`
  （文件名与 MIME 都不对）。现在按操作映射输出扩展名。
* **OCR 的 `optimize` 是复选框**，前端发 `false`、后端要 0-3 档，语义对不上；
  现在是有中文说明的 0/1/2/3 下拉，后端 `Field(ge=0, le=3)` 校验。
* **OCR 输出类型前端硬编码 3 项**，漏了 `pdfa-1/2/3`；现在完全由后端能力表驱动。
* 新增 `tests/test_frontend_contract.py`：比对后端 `capability_summary()` 与前端
  `app/static/js/app.js` 的操作定义，防止「后端有、前端没入口」这类漂移。

### 许可

MIT。刻意避开 Ghostscript(AGPL-3.0)、PyMuPDF(AGPL-3.0)、Poppler(GPL-2.0)，
以保证整体许可干净；Pandoc 是 GPL-2.0+，仅以独立进程调用且不随仓库分发。
详见 `THIRD_PARTY_NOTICES.md`。
