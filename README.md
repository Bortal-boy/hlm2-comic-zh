# Hotline Miami 2: Wrong Number Digital Comic（迈阿密热线2：空号） — 简体中文汉化 Mod

为 Steam 版《Hotline Miami 2: Wrong Number Digital Comic》（AppID 341190）的
5 期数字漫画制作的简体中文汉化补丁：55 页正文逐页重绘（原文清除 + 中文嵌字），
另含界面按钮翻译。

## 这是什么

- 游戏本身是 NW.js 应用，整个漫画阅读器（`src/index.html`、`src/issues/*.png`
  等 131 个文件）以 zip 形式追加在 `hlm2comics.exe` 末尾。
- 漫画原文直接画在 973×1440 的 PNG 页面上（共 60 张，5 张封面保留原样），
  所以汉化方式是：从**玩家自己的 exe** 里取出原始页面 → 用 `data/pages/*.json`
  中的译文与排版参数重绘 → 把新页面和翻译后的 `index.html` 重新打包回 exe。
- 仓库里**没有**原版漫画图片，也没有汉化后的整页图：只有译文数据、排版脚本、
  OFL 字体和补丁工具。所有图片都在本地由你的正版副本生成。

## 使用

需要 Windows + Python 3.10 或更新版本。

```powershell
git clone <repo-url> hlm2-comic-zh
cd hlm2-comic-zh
python -m pip install -r requirements.txt

# 自动定位 Steam 安装目录并打补丁（写入 hlm2comics.exe，先备份）
python tools/apply.py

# 指定游戏目录
python tools/apply.py --game "D:\SteamLibrary\steamapps\common\Hotline Miami 2 Wrong Number Digital Comic"

# 只生成汉化后的页面 PNG（不写 exe）
python tools/apply.py --pages-only out_pages

# 查看当前状态
python tools/apply.py --check

# 还原原版 exe
python tools/apply.py --restore
```

备份位置：`%LOCALAPPDATA%\hlm2-comic-zh\backup\hlm2comics.exe`，
安装记录：`%LOCALAPPDATA%\hlm2-comic-zh\manifest.json`。

**Steam 更新或“验证游戏文件完整性”后**，`hlm2comics.exe` 会被 Steam 还原成英文原版，
重新运行 `python tools/apply.py` 即可。

## 仓库结构

```
├─ tools/
│  ├─ apply.py       # 打补丁 / 还原 / 检查 / 仅导出页面
│  ├─ extract.py     # 把 exe 内嵌 zip 解出来（开发用）
│  └─ render.py      # 页面重绘：清字、气泡识别、中文自动排版
├─ data/pages/*.json # 55 页译文与排版数据
├─ assets/fonts/     # Noto Sans SC Bold（SIL OFL 1.1）与许可证
├─ schema/           # 页面数据 JSON Schema
├─ tests/            # 数据校验 + 打包往返测试（unittest，无第三方依赖除渲染库）
└─ .github/workflows/ci.yml
```

页面数据示例：

```json
{
  "page": "b01-p02",
  "image": "b01-p02.png",
  "size": [973, 1440],
  "blocks": [
    {
      "id": "b01-p02-01",
      "zh": "……原来这就是结局的模样。",
      "rect": [78, 99, 308, 129],
      "wipe": [[[75, 96], [311, 96], [311, 132], [75, 132]]]
    }
  ]
}
```

- `rect`：文字块区域；`wipe`：原文清除区域（多边形列表）。
- 可选字段：`ink`/`bg`（前景/背景色，白字黑底时用）、`angle`、`max_size`、
  `min_size`、`pad`、`line_gap`、`stroke` 等，见 `schema/page.schema.json`。
- 译文中的 `\n` 为强制换行。

## 开发

```powershell
python -m unittest discover -s tests -v
```

渲染流程（`tools/render.py`）：

1. 找到文字块所在的白色气泡 / 黑色底块（连通域 + 距离变换去掉气泡尾巴）；
2. 填掉旧文字（气泡内部整块填背景色；跨出气泡的退化情况按 `rect` 擦除）；
3. 在气泡内框里用 Noto Sans SC Bold 自动选字号、按宽度折行、居中绘制。

## 致谢与许可

- 原漫画 © Dennaton Games / Devolver Digital；Story: Maurizio Furini &
  Federico Chemello；Art & Lettering: Alberto Massaggia；Colors: Riccardo Gamba &
  Elisa Chemello；Logo & Graphics: Elisa Chemello；Adaptation assistance: Fedra
  Grillotti；Artistic direction: Dennis Wedin & Jonatan Söderström。
- 字体：Noto Sans SC Bold，SIL Open Font License 1.1（见 `assets/fonts/OFL.txt`）。
- 本仓库代码以 MIT 许可发布（见 `LICENSE`）；译文数据仅作为汉化补丁的一部分提供。
